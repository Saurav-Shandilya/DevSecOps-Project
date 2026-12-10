"""Identity, workspaces and enforceable tenant isolation."""

import sqlalchemy as sa
from alembic import op

revision = "20261210_01"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = ("organizations", "memberships", "invitations", "projects", "audit_logs", "user_preferences")
ROLES = "role IN ('owner', 'administrator', 'developer', 'reviewer', 'viewer')"
SCOPE = "public.app_organization()"
ACTOR = "public.app_actor()"
MANAGER = "public.app_role(organization_id) IN ('owner', 'administrator')"


def timestamp(name="created_at", nullable=False, default=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable,
                     server_default=sa.func.now() if default else None)


def created():
    return timestamp(default=True)


def ident():
    return sa.Column("id", sa.Uuid(), primary_key=True)


def user_ref(name, primary_key=False):
    return sa.Column(name, sa.Uuid(), sa.ForeignKey("users.id"), nullable=False, primary_key=primary_key)


def org_ref(primary_key=False):
    return sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False,
                     primary_key=primary_key)


def upgrade():
    op.create_table("users", ident(),
                    sa.Column("email", sa.String(254), nullable=False, unique=True),
                    sa.Column("name", sa.String(100), nullable=False),
                    sa.Column("password_hash", sa.String(255), nullable=False), created())
    op.create_table("user_preferences",
                    sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                              primary_key=True),
                    sa.Column("theme", sa.String(5), nullable=False, server_default="light"),
                    sa.CheckConstraint("theme IN ('light', 'dark')", name="user_theme"))
    op.create_table("sessions", sa.Column("verifier", sa.String(64), primary_key=True),
                    sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                              nullable=False), timestamp("expires_at"), created())
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])
    op.create_table("organizations", ident(), sa.Column("slug", sa.String(80), nullable=False, unique=True),
                    sa.Column("name", sa.String(100), nullable=False), user_ref("created_by"), created())
    op.create_table("memberships", org_ref(primary_key=True), user_ref("user_id", primary_key=True),
                    sa.Column("role", sa.String(16), nullable=False),
                    sa.CheckConstraint(ROLES, name="membership_role"), created())
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])
    op.create_table("invitations", ident(), org_ref(), user_ref("issuer_id"),
                    sa.Column("email", sa.String(254), nullable=False),
                    sa.Column("role", sa.String(16), nullable=False),
                    sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
                    timestamp("expires_at"), timestamp("accepted_at", nullable=True),
                    timestamp("revoked_at", nullable=True), created(),
                    sa.CheckConstraint(ROLES + " AND role <> 'owner'", name="invitation_role"))
    op.create_index("ix_invitations_organization_id", "invitations", ["organization_id"])
    op.create_table("projects", ident(), org_ref(), user_ref("created_by"),
                    sa.Column("slug", sa.String(80), nullable=False),
                    sa.Column("name", sa.String(100), nullable=False),
                    sa.Column("description", sa.String(280), nullable=False, server_default=""), created(),
                    sa.UniqueConstraint("organization_id", "slug", name="project_org_slug"))
    op.create_index("ix_projects_organization_id", "projects", ["organization_id"])
    op.create_table("audit_logs", ident(), org_ref(), user_ref("actor_id"),
                    sa.Column("action", sa.String(60), nullable=False),
                    sa.Column("subject", sa.String(254), nullable=False), created())
    op.create_index("audit_org_time", "audit_logs", ["organization_id", "created_at"])

    op.execute("""
        CREATE FUNCTION public.app_actor() RETURNS uuid
        LANGUAGE sql STABLE SET search_path = pg_catalog AS
        $$ SELECT nullif(current_setting('devsecops.actor_id', true), '')::uuid $$;
        CREATE FUNCTION public.app_organization() RETURNS uuid
        LANGUAGE sql STABLE SET search_path = pg_catalog AS
        $$ SELECT nullif(current_setting('devsecops.organization_id', true), '')::uuid $$;
        CREATE FUNCTION public.app_role(target uuid) RETURNS text
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT role FROM public.memberships
            WHERE organization_id = target AND user_id = public.app_actor()
        $$;
        CREATE FUNCTION public.app_created(target uuid) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT EXISTS (SELECT 1 FROM public.organizations
                WHERE id = target AND created_by = public.app_actor())
        $$;
        CREATE FUNCTION public.app_invitee(address text, verifier text) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT verifier = nullif(current_setting('devsecops.invite_digest', true), '')
                AND EXISTS (SELECT 1 FROM public.users WHERE id = public.app_actor() AND email = address)
        $$;
        CREATE FUNCTION public.app_invited(target uuid, assigned_role text) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT EXISTS (SELECT 1 FROM public.invitations
                WHERE organization_id = target AND role = assigned_role
                AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at > now()
                AND public.app_invitee(email, token_hash))
        $$;
        REVOKE ALL ON FUNCTION public.app_actor(), public.app_organization(), public.app_role(uuid),
            public.app_created(uuid), public.app_invitee(text, text), public.app_invited(uuid, text)
            FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.app_actor(), public.app_organization(), public.app_role(uuid),
            public.app_created(uuid), public.app_invitee(text, text), public.app_invited(uuid, text)
            TO devsecops_app;
    """)
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY preferences_owner ON public.user_preferences
            USING (user_id = {ACTOR}) WITH CHECK (user_id = {ACTOR});
        CREATE POLICY organizations_read ON public.organizations FOR SELECT
            USING (public.app_role(id) IS NOT NULL OR (id = {SCOPE} AND created_by = {ACTOR}));
        CREATE POLICY organizations_create ON public.organizations FOR INSERT
            WITH CHECK (id = {SCOPE} AND created_by = {ACTOR});
        CREATE POLICY organizations_manage ON public.organizations FOR UPDATE
            USING (id = {SCOPE} AND public.app_role(id) IN ('owner', 'administrator'))
            WITH CHECK (id = {SCOPE} AND public.app_role(id) IN ('owner', 'administrator'));
        CREATE POLICY memberships_read ON public.memberships FOR SELECT
            USING (user_id = {ACTOR} OR (organization_id = {SCOPE} AND public.app_role(organization_id) IS NOT NULL));
        CREATE POLICY memberships_join ON public.memberships FOR INSERT
            WITH CHECK (organization_id = {SCOPE} AND user_id = {ACTOR}
                AND ((role = 'owner' AND public.app_created(organization_id))
                     OR public.app_invited(organization_id, role)));
        CREATE POLICY memberships_manage ON public.memberships FOR UPDATE
            USING (organization_id = {SCOPE} AND {MANAGER} AND role <> 'owner'
                AND (role <> 'administrator' OR public.app_role(organization_id) = 'owner'))
            WITH CHECK (organization_id = {SCOPE} AND {MANAGER} AND role <> 'owner'
                AND (role <> 'administrator' OR public.app_role(organization_id) = 'owner'));
        CREATE POLICY memberships_remove ON public.memberships FOR DELETE
            USING (organization_id = {SCOPE} AND {MANAGER} AND role <> 'owner'
                AND (role <> 'administrator' OR public.app_role(organization_id) = 'owner'));
        CREATE POLICY invitations_read ON public.invitations FOR SELECT
            USING ((organization_id = {SCOPE} AND {MANAGER}) OR public.app_invitee(email, token_hash));
        CREATE POLICY invitations_create ON public.invitations FOR INSERT
            WITH CHECK (organization_id = {SCOPE} AND {MANAGER} AND issuer_id = {ACTOR}
                AND (role <> 'administrator' OR public.app_role(organization_id) = 'owner'));
        CREATE POLICY invitations_update ON public.invitations FOR UPDATE
            USING ((organization_id = {SCOPE} AND {MANAGER}) OR public.app_invitee(email, token_hash))
            WITH CHECK (organization_id = {SCOPE} AND ({MANAGER} OR public.app_invitee(email, token_hash)));
        CREATE POLICY projects_read ON public.projects FOR SELECT
            USING (organization_id = {SCOPE} AND public.app_role(organization_id) IS NOT NULL);
        CREATE POLICY projects_create ON public.projects FOR INSERT
            WITH CHECK (organization_id = {SCOPE} AND created_by = {ACTOR}
                AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer'));
        CREATE POLICY audit_read ON public.audit_logs FOR SELECT
            USING (organization_id = {SCOPE} AND public.app_role(organization_id) IS NOT NULL);
        CREATE POLICY audit_insert ON public.audit_logs FOR INSERT
            WITH CHECK (organization_id = {SCOPE} AND actor_id = {ACTOR}
                AND public.app_role(organization_id) IS NOT NULL);
    """)
    op.execute("""
        GRANT SELECT ON public.alembic_version TO devsecops_app;
        GRANT SELECT, INSERT ON public.users TO devsecops_app;
        GRANT UPDATE (name, password_hash) ON public.users TO devsecops_app;
        GRANT SELECT, INSERT, UPDATE ON public.user_preferences TO devsecops_app;
        GRANT SELECT, INSERT, DELETE ON public.sessions TO devsecops_app;
        GRANT SELECT, INSERT ON public.organizations TO devsecops_app;
        GRANT UPDATE (name) ON public.organizations TO devsecops_app;
        GRANT SELECT, INSERT, DELETE ON public.memberships TO devsecops_app;
        GRANT UPDATE (role) ON public.memberships TO devsecops_app;
        GRANT SELECT, INSERT ON public.invitations TO devsecops_app;
        GRANT UPDATE (accepted_at, revoked_at) ON public.invitations TO devsecops_app;
        GRANT SELECT, INSERT ON public.projects, public.audit_logs TO devsecops_app;
    """)


def downgrade():
    for table in ("audit_logs", "projects", "invitations", "memberships", "organizations", "sessions",
                  "user_preferences", "users"):
        op.drop_table(table)
    op.execute("""
        DROP FUNCTION public.app_invited(uuid, text), public.app_invitee(text, text),
            public.app_created(uuid), public.app_role(uuid), public.app_organization(), public.app_actor()
    """)

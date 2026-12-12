from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, SecretStr, StringConstraints, model_validator

from ..schemas import Input, Name

ProviderName = Literal["github", "gitlab"]
EnvironmentName = Literal["development", "preview", "testing", "staging", "production"]
Availability = Literal["build", "runtime", "both"]
ENVIRONMENTS = ("development", "preview", "testing", "staging", "production")
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]
Command = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
VariableName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")]
DecimalID = Annotated[str, StringConstraints(pattern=r"^\d{1,20}$")]


class Enrollment(Input):
    provider: ProviderName
    label: Name
    app_id: DecimalID | None = None
    installation_id: DecimalID | None = None
    installation_repository: Text | None = None
    private_key: SecretStr | None = Field(default=None, max_length=12_000)
    webhook_secret: SecretStr | None = Field(default=None, min_length=12, max_length=256)
    token: SecretStr | None = Field(default=None, max_length=1024)

    @model_validator(mode="after")
    def provider_credential(self):
        if self.provider == "github" and self.app_id and (self.installation_id or self.installation_repository) and self.private_key:
            if self.token is None:
                return self
        if self.provider == "gitlab" and self.token and len(self.token.get_secret_value()) >= 10:
            if not any((self.app_id, self.installation_id, self.installation_repository, self.private_key)):
                return self
        raise ValueError("Enter only the credential fields for the selected provider.")

    def credentials(self) -> dict:
        if self.provider == "github":
            return {"provider": self.provider, "app_id": self.app_id, "installation_id": self.installation_id,
                    "private_key": self.private_key.get_secret_value(), "installation_repository": self.installation_repository}
        return {"provider": self.provider, "token": self.token.get_secret_value()}


class Selection(Input):
    provider: ProviderName
    connection_id: UUID | None = None
    full_name: Text
    branch: Text
    root: Text = "."


class FirstImport(Selection):
    project_name: Name


class Revision(Input):
    revision: int = Field(ge=0)


class RepositoryUpdate(Selection, Revision):
    pass


class Build(Input):
    project_name: Name
    framework: Text = ""
    root: Text = "."
    runtime_version: Text = ""
    install: Command = ""
    build: Command = ""
    test: Command = ""
    start: Command = ""
    output_directory: Text = ""
    port: int | None = Field(default=None, ge=1, le=65_535)
    dockerfile: Text = ""
    timeout_seconds: int = Field(default=600, ge=30, le=3600)


class BuildSave(Revision):
    configuration: Build


class Publish(Revision):
    environment: EnvironmentName
    environment_revision: int = Field(ge=0)
    skip_variables: bool = False


class VariableWrite(Input):
    name: VariableName
    value: SecretStr | None = Field(default=None, max_length=12_288)
    sensitive: bool = True
    required: bool = False
    availability: Availability = "runtime"
    public_ack: bool = False


class VariableSave(VariableWrite, Revision):
    pass


class ImportOptions(Revision):
    replace: bool = False
    public_ack: bool = False


class AccessWrite(Input):
    restricted: bool
    user_ids: list[UUID] = Field(default_factory=list, max_length=100)


class LifecycleWrite(Input):
    archived: bool

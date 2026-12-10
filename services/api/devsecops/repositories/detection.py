"""Inspect bounded provider snapshots. No archive is written to a filesystem."""

import gzip
import io
import json
import posixpath
import re
import tarfile
import tomllib
from pathlib import PurePosixPath

from ..errors import Problem

DETECTOR_VERSION = "2.0.0"
MAX_ARCHIVE_BYTES = 24 * 1024 * 1024
MAX_EXPANDED_BYTES = 96 * 1024 * 1024
MAX_MEMBERS = 8000
MAX_FILE_BYTES = 96 * 1024
MAX_TEXT_BYTES = 4 * 1024 * 1024
ENV_SAMPLES = {".env.example", ".env.template", ".env.sample"}
MANIFESTS = {
    "package.json": "JavaScript", "pyproject.toml": "Python", "requirements.txt": "Python",
    "Pipfile": "Python", "setup.py": "Python", "pom.xml": "Java", "build.gradle": "Java",
    "build.gradle.kts": "Java", "go.mod": "Go", "index.html": "Static",
}
COMPOSE = {"compose.yml", "compose.yaml", "docker-compose.yml", "docker-compose.yaml"}
LOCKS = {
    "package-lock.json": "npm", "npm-shrinkwrap.json": "npm", "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "Yarn", "uv.lock": "uv", "poetry.lock": "Poetry", "go.sum": "Go modules",
}
CONFIGS = {
    "tsconfig.json", ".nvmrc", ".node-version", ".python-version", ".tool-versions", ".gitlab-ci.yml",
    "gradle.properties", "pytest.ini", "manage.py", "pnpm-workspace.yaml", "turbo.json", "nx.json",
}
SOURCE_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".java", ".go", ".html", ".css"}
EXCLUDE_DIRS = {".git", "node_modules", ".venv", "__pycache__", "dist", "vendor", "coverage", "target"}
ENV_REFERENCE = re.compile(
    r"""(?:process\.env|import\.meta\.env)\s*\.\s*([A-Za-z_][A-Za-z0-9_]*)"""
    r"""|(?:process\.env|import\.meta\.env|os\.environ)\s*\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]"""
    r"""|(?:os\.getenv|os\.environ\.get|System\.getenv|os\.Getenv|os\.LookupEnv)\s*\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]"""
)
ENV_DECLARATION = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
ENV_EXPANSION = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)[}:?+\-]")
DOCKER = re.compile(r"^(?:Dockerfile(?:\.[\w-]+)?|[\w.-]+\.Dockerfile)$", re.I)


class LimitedReader:
    def __init__(self, stream):
        self.stream = stream
        self.remaining = MAX_EXPANDED_BYTES

    def read(self, size: int) -> bytes:
        data = self.stream.read(min(size, self.remaining + 1))
        self.remaining -= len(data)
        if self.remaining < 0:
            raise Problem(422, "snapshot_too_large", "The expanded snapshot exceeds the analysis limit.")
        return data


def valid_root(value: str) -> str:
    if value in {"", "."}:
        return "."
    if value.startswith("/") or "\\" in value or any(
        part in {"", ".", ".."} for part in value.split("/")
    ) or any(ord(char) < 32 for char in value):
        raise Problem(422, "invalid_root", "Use a repository-relative directory such as apps/web.")
    return value


def _archive_path(value: str) -> str:
    value = value.removeprefix("./").rstrip("/")
    if len(value) > 500 or value.count("/") > 32:
        raise Problem(422, "invalid_snapshot_path", "A snapshot path exceeds the analysis limit.")
    valid_root(value)
    return value


def _interesting(path: PurePosixPath) -> bool:
    name = path.name
    if name.startswith(".env") and name not in ENV_SAMPLES:
        return False
    if path.parts[:2] == (".github", "workflows"):
        return path.suffix in {".yaml", ".yml"}
    return (
        name in MANIFESTS or name in COMPOSE or name in LOCKS or name in CONFIGS or name in ENV_SAMPLES
        or bool(DOCKER.fullmatch(name)) or path.suffix.lower() in SOURCE_SUFFIXES
        or name.startswith(("vite.config.", "next.config.", "jest.config.", "vitest.config."))
    )


def archive_files(archive: bytes) -> tuple[dict[str, str], set[str], bool]:
    if len(archive) > MAX_ARCHIVE_BYTES:
        raise Problem(422, "snapshot_too_large", "The repository snapshot exceeds the analysis limit.")
    files: dict[str, str] = {}
    directories = {"."}
    covered = 0
    seen: set[str] = set()
    archive_root: str | None = None
    partial = False
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(archive)) as inflated:
            with tarfile.open(fileobj=LimitedReader(inflated), mode="r|") as tar:
                for index, member in enumerate(tar):
                    if index >= MAX_MEMBERS:
                        raise Problem(422, "snapshot_too_large", "The snapshot contains too many entries.")
                    components = _archive_path(member.name).split("/", 1)
                    if archive_root is None:
                        archive_root = components[0]
                    if archive_root != components[0]:
                        raise Problem(422, "invalid_snapshot", "The snapshot does not have a single source root.")
                    if len(components) == 1 or not (member.isdir() or member.isfile()):
                        continue
                    path = PurePosixPath(components[1])
                    if any(part in EXCLUDE_DIRS for part in path.parts):
                        continue
                    if member.isdir():
                        directories.add(str(path))
                        continue
                    if str(path) in seen:
                        raise Problem(422, "invalid_snapshot", "The snapshot contains duplicate file paths.")
                    seen.add(str(path))
                    directories.update(str(parent) for parent in path.parents)
                    if not _interesting(path):
                        continue
                    if member.size > MAX_FILE_BYTES or covered + member.size > MAX_TEXT_BYTES:
                        partial = True
                        continue
                    stream = tar.extractfile(member)
                    if stream is not None:
                        raw = stream.read()
                        covered += len(raw)
                        if b"\x00" not in raw:
                            files[str(path)] = raw.decode("utf-8", errors="replace")
    except (OSError, EOFError, tarfile.TarError) as exc:
        raise Problem(422, "invalid_snapshot", "The repository provider returned an unreadable archive.") from exc
    return files, directories, partial


def _read_package(content: str) -> dict:
    try:
        package = json.loads(content)
    except (ValueError, RecursionError):
        return {}
    return package if isinstance(package, dict) else {}


def _keys(value: object) -> set[str]:
    return set(value) if isinstance(value, dict) else set()


def _version(value: object) -> str:
    if not isinstance(value, str):
        return ""
    version = value.split("#", 1)[0].strip()
    term = r"(?:[<>=!~^]{1,2}\s*)?v?\d{1,4}(?:\.(?:\d{1,4}|[xX*])){0,2}(?:-[a-zA-Z0-9.\-]{1,14})?"
    if len(version) <= 80 and (
        re.fullmatch(rf"{term}(?:(?:\s*,\s*|\s*\|\|\s*|\s+){term})*", version)
        or re.fullmatch(r"lts/(?:[a-z]{1,15}|\*)", version)
    ):
        return version
    return ""


def _safe_name(value: object, fallback: str) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[@A-Za-z0-9_./-]{1,100}", value) else fallback


def _root(path: str) -> str:
    return posixpath.dirname(path) or "."


def _in_root(path: str, root: str) -> bool:
    return root == "." or path.startswith(root + "/")


def _runtime(path: str, language: str, content: str, local: dict[str, str], package: dict) -> str:
    if language in {"JavaScript", "TypeScript"}:
        engines = package.get("engines")
        return _version(local.get(".nvmrc") or local.get(".node-version") or (
            engines.get("node") if isinstance(engines, dict) else None
        ))
    if language == "Python":
        if ".python-version" in local:
            return _version(local[".python-version"])
        try:
            metadata = tomllib.loads(content).get("project")
        except (ValueError, RecursionError):
            return ""
        return _version(metadata.get("requires-python")) if isinstance(metadata, dict) else ""
    patterns = {
        "Java": r"<java.version>\s*([^<]+)|JavaLanguageVersion\.of\((\d+)\)|sourceCompatibility\s*=?\s*['\"]?(\d+)",
        "Go": r"(?m)^go\s+(\d+(?:\.\d+)+)",
    }
    match = re.search(patterns[language], content) if language in patterns else None
    return _version(next(group for group in match.groups() if group)) if match else ""


def _service(directory: str, manifest: str, local: dict[str, str]) -> dict:
    name = PurePosixPath(manifest).name
    content = local[name]
    language = MANIFESTS[name]
    framework, manager = language, ""
    package: dict = {}
    commands = dict(install="", build="", test="", start="")
    testing: list[str] = []
    technologies: list[str] = []
    output = ""
    entry = ""
    if language == "JavaScript":
        package = _read_package(content)
        dependencies = _keys(package.get("dependencies")) | _keys(package.get("devDependencies"))
        scripts = _keys(package.get("scripts"))
        declared_manager = str(package.get("packageManager", "")).partition("@")[0]
        manager = next((LOCKS[lock] for lock in local if lock in LOCKS and LOCKS[lock] in {
            "npm", "pnpm", "Yarn",
        }), {"npm": "npm", "pnpm": "pnpm", "yarn": "Yarn"}.get(declared_manager, "npm"))
        cli = manager.lower()
        language = "TypeScript" if "typescript" in dependencies or "tsconfig.json" in local else language
        framework = next((label for key, label in (
            ("next", "Next.js"), ("express", "Express"), ("vite", "Vite"), ("react", "React"),
        ) if key in dependencies), "Node.js")
        technologies = [label for key, label in (
            ("next", "Next.js"), ("express", "Express"), ("vite", "Vite"), ("react", "React"),
        ) if key in dependencies]
        testing = [label for key, label in (("vitest", "Vitest"), ("jest", "Jest")) if key in dependencies]
        commands["install"] = ("npm ci" if any(lock in local for lock in ("package-lock.json", "npm-shrinkwrap.json"))
                               else f"{cli} install")
        for command in ("build", "test", "start"):
            if command in scripts:
                commands[command] = f"{cli} run {command}"
        if not commands["start"] and "dev" in scripts:
            commands["start"] = f"{cli} run dev"
        output = {"Vite": "dist", "Next.js": ".next"}.get(framework, "")
        main = package.get("main")
        if isinstance(main, str) and main.removeprefix("./") in local:
            entry = main.removeprefix("./")
        else:
            entry = next((path for path in ("src/main.tsx", "src/main.jsx", "src/main.ts", "src/index.ts",
                                           "app/page.tsx", "pages/index.tsx", "server.js", "index.js")
                          if path in local), "")
    elif language == "Python":
        dependencies = "\n".join(local.get(item, "") for item in ("requirements.txt", "pyproject.toml", "Pipfile"))
        framework = next((label for key, label in (
            ("fastapi", "FastAPI"), ("flask", "Flask"), ("django", "Django"),
        ) if re.search(rf"\b{key}\b", dependencies, re.I)), "Python")
        manager = "uv" if "uv.lock" in local else "Poetry" if "poetry.lock" in local else "pip"
        commands["install"] = {"uv": "uv sync --locked", "Poetry": "poetry install"}.get(
            manager, "python -m pip install -r requirements.txt" if "requirements.txt" in local else
            "python -m pip install ." if name == "pyproject.toml" else ""
        )
        if "pytest.ini" in local or re.search(r"\bpytest\b", dependencies) or any(
            PurePosixPath(path).name.startswith("test_") for path in local
        ):
            testing = ["Pytest"]
            commands["test"] = "python -m pytest"
        entry = next((path for path in ("manage.py", "app/main.py", "src/main.py", "main.py", "app.py")
                      if path in local), "")
        if framework == "Django" and entry == "manage.py":
            commands["start"] = "python manage.py runserver 0.0.0.0:8000"
        if framework in {"FastAPI", "Flask"} and entry and re.search(r"(?m)^app\s*=", local[entry]):
            module = entry.removesuffix(".py").replace("/", ".")
            if re.fullmatch(r"[A-Za-z_][\w.]*", module):
                commands["start"] = (f"uvicorn {module}:app --host 0.0.0.0" if framework == "FastAPI"
                                     else f"flask --app {module} run --host=0.0.0.0")
    elif language == "Java":
        framework = "Spring Boot" if re.search(r"spring-boot|org\.springframework\.boot", content) else "Java"
        manager = "Maven" if name == "pom.xml" else "Gradle"
        testing = ["JUnit"] if re.search(r"junit|spring-boot-starter-test", content) else []
        tool = "mvn" if manager == "Maven" else "gradle"
        commands.update(build=f"{tool} package" if manager == "Maven" else f"{tool} build", test=f"{tool} test")
        if framework == "Spring Boot":
            commands["start"] = "mvn spring-boot:run" if manager == "Maven" else "gradle bootRun"
        output = "target" if manager == "Maven" else "build/libs"
        entry = next((path for path, source in local.items() if path.endswith(".java")
                      and ("@SpringBootApplication" in source or "public static void main" in source)), "")
    elif language == "Go":
        manager = "Go modules"
        commands.update(install="go mod download", build="go build ./...", test="go test ./...")
        testing = ["Go Test"] if any(path.endswith("_test.go") for path in local) else []
        entry = next((path for path, source in local.items() if path.endswith(".go")
                      and re.search(r"(?m)^package main\b", source)), "")
        if entry:
            target = _root(entry)
            if re.fullmatch(r"[\w./-]+", target):
                commands["start"] = "go run ." if target == "." else f"go run ./{target}"
    else:
        framework = "Static website"
        entry = "index.html"
        output = "."
    return {
        "root": directory, "name": _safe_name(package.get("name"), directory if directory != "." else "Repository"),
        "language": language, "framework": framework, "manager": manager,
        "runtime": _runtime(manifest, language, content, local, package), "testing": testing,
        "entry_point": entry, "evidence": manifest, "commands": commands, "output_directory": output,
        "technologies": technologies or [framework],
        "dockerfile": next((path for path in local if DOCKER.fullmatch(path)), ""),
        "port": {"FastAPI": 8000, "Flask": 5000, "Django": 8000, "Next.js": 3000, "Vite": 5173,
                 "Spring Boot": 8080}.get(framework),
    }


def _env_hints(files: dict[str, str]) -> list[dict]:
    hints: dict[str, list[dict]] = {}
    for filename, content in files.items():
        path = PurePosixPath(filename)
        environment_indent: int | None = None
        for number, line in enumerate(content.splitlines(), 1):
            matches = []
            if path.name in ENV_SAMPLES:
                declaration = ENV_DECLARATION.match(line)
                if declaration:
                    matches.append(declaration[1])
            elif path.name in COMPOSE:
                matches.extend(ENV_EXPANSION.findall(line))
                indent = len(line) - len(line.lstrip())
                if re.match(r"^\s*environment:\s*(?:#.*)?$", line):
                    environment_indent = indent
                elif line.strip() and not line.lstrip().startswith("#") and environment_indent is not None:
                    if indent <= environment_indent:
                        environment_indent = None
                    else:
                        declaration = re.match(r"^\s*(?:-\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|:|$)", line)
                        if declaration:
                            matches.append(declaration[1])
            else:
                matches.extend(next(group for group in match.groups() if group)
                               for match in ENV_REFERENCE.finditer(line))
            for name in matches:
                if len(name) > 128 or (name not in hints and len(hints) >= 120):
                    continue
                evidence = hints.setdefault(name, [])
                if len(evidence) < 4 and not any(item["file"] == filename for item in evidence):
                    evidence.append({"file": filename, "line": number})
    return [{"name": name, "evidence": evidence, "required": None} for name, evidence in sorted(hints.items())]


def analyze(archive: bytes, root: str) -> dict:
    root = valid_root(root)
    files, directories, partial = archive_files(archive)
    if root not in directories:
        raise Problem(422, "root_not_found", "The selected root does not exist in the pinned commit.")
    relevant = {path: source for path, source in files.items() if _in_root(path, root)}
    manifests = [path for path in relevant if PurePosixPath(path).name in MANIFESTS]
    candidates: dict[tuple[str, str], str] = {}
    for path in sorted(manifests, key=lambda item: list(MANIFESTS).index(PurePosixPath(item).name)):
        name = PurePosixPath(path).name
        candidates.setdefault((_root(path), MANIFESTS[name]), path)
    application_roots = {directory for directory, _ in candidates}
    files_by_application: dict[str, dict[str, str]] = {}
    for path, source in relevant.items():
        directory = next((str(parent) for parent in PurePosixPath(path).parents
                          if str(parent) in application_roots), None)
        if directory is not None:
            local_path = path if directory == "." else path.removeprefix(directory + "/")
            files_by_application.setdefault(directory, {})[local_path] = source
    services = []
    for (directory, language), filename in list(candidates.items())[:30]:
        if language == "Static" and (directory, "JavaScript") in candidates:
            continue
        local = files_by_application.get(directory, {})
        if PurePosixPath(filename).name in local:
            services.append(_service(directory, filename, local))
    suffixes = {PurePosixPath(path).suffix.lower() for path in relevant}
    detected = {service["language"] for service in services}
    detected.update(label for suffix, label in (
        (".js", "JavaScript"), (".jsx", "JavaScript"), (".ts", "TypeScript"), (".tsx", "TypeScript"),
        (".py", "Python"), (".java", "Java"), (".go", "Go"), (".html", "HTML"), (".css", "CSS"),
    ) if suffix in suffixes)
    return {
        "detector_version": DETECTOR_VERSION, "root": root, "languages": sorted(detected - {"Static"}),
        "services": services, "monorepo": len({service["root"] for service in services}) > 1,
        "manifests": sorted(manifests)[:160], "files": sorted(relevant)[:180],
        "dockerfiles": sorted(path for path in relevant if DOCKER.fullmatch(PurePosixPath(path).name))[:50],
        "compose_files": sorted(path for path in relevant if PurePosixPath(path).name in COMPOSE)[:50],
        "workflows": sorted(path for path in files if path.startswith(".github/workflows/")
                            or PurePosixPath(path).name == ".gitlab-ci.yml")[:60],
        "environment_hints": _env_hints(relevant), "coverage_limited": partial or len(candidates) > 30,
        "warnings": ["Review suggested commands, directories, and ports before saving."]
        + (["Some files exceeded bounded analysis limits."] if partial else []),
    }

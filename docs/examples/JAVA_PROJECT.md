# Example: Java Project

Walkthrough grounded in `detection.py` and Maven/Gradle test fixtures (`services/api/tests/fixtures/multi/{java,gradle}`).

## 1. Maven & Gradle Detection (`detection.py`)

- Recognizes `pom.xml` (Maven) and `build.gradle` / `build.gradle.kts` + `gradle.properties` (Gradle).
- Automatically excludes build output directories (`target/`, `.gradle/`) while inspecting manifests, Dockerfiles, and `System.getenv(...)` references.

## 2. Security & Pipeline Profile

- Automatically includes:
  - Build & unit test stages tailored to the configured Maven/Gradle build/test commands in Onboarding Step 2
  - **`Gitleaks 8.24.3`** (secret exposure check)
  - **`Semgrep 1.145.0`** (Java SAST rules)
  - **`Trivy fs`** & **`Grype fs`** (Maven/Gradle dependency CVE scanning)
  - **`Syft SBOM`** (CycloneDX/SPDX library inventory)
  - **`Hadolint` + Image Scanners** when containerized via a `Dockerfile`


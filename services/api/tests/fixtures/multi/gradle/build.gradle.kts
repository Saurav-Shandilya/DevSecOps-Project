plugins { id("org.springframework.boot") }
java { toolchain { languageVersion = JavaLanguageVersion.of(21) } }
dependencies { testImplementation("org.junit.jupiter:junit-jupiter") }

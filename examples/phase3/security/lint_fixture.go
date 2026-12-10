package lintfixture

import "crypto/tls"

// This fixture is analyzed statically and never makes a connection.
func exampleTLS() tls.Config {
	return tls.Config{InsecureSkipVerify: true}
}

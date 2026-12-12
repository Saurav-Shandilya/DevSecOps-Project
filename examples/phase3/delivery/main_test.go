package main

import (
	"bufio"
	"fmt"
	"net"
	"testing"
)

func TestHealth(t *testing.T) {
	for path, expected := range map[string]string{"/health": "200 OK", "/missing": "404 Not Found"} {
		client, server := net.Pipe()
		go serve(server, func() bool { return true })
		_, err := fmt.Fprintf(client, "GET %s HTTP/1.1\r\n", path)
		if err != nil {
			t.Fatal(err)
		}
		line, err := bufio.NewReader(client).ReadString('\n')
		client.Close()
		if err != nil || line != "HTTP/1.1 "+expected+"\r\n" {
			t.Fatalf("unexpected response %q: %v", line, err)
		}
	}
}

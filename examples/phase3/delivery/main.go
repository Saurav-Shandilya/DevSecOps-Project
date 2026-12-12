package main

import (
	"bufio"
	"fmt"
	"net"
	"net/textproto"
	"os"
	"time"
)

// This fixture serves one bounded readiness request per connection.
func serve(connection net.Conn, ready func() bool) {
	defer connection.Close()
	if err := connection.SetDeadline(time.Now().Add(2 * time.Second)); err != nil {
		return
	}
	reader := textproto.NewReader(bufio.NewReader(connection))
	line, err := reader.ReadLine()
	if err != nil {
		return
	}
	status := "404 Not Found"
	if line == "GET /health HTTP/1.1" {
		status = "503 Service Unavailable"
		if ready() {
			status = "200 OK"
		}
	}
	fmt.Fprintf(connection, "HTTP/1.1 %s\r\nContent-Length: 0\r\nConnection: close\r\n\r\n", status)
}

func ready() bool {
	if os.Getenv("FIXTURE_MODE") == "unhealthy" {
		return false
	}
	if backend := os.Getenv("FIXTURE_BACKEND"); backend != "" {
		connection, err := net.DialTimeout("tcp", backend, time.Second)
		if err != nil {
			return false
		}
		connection.Close()
	}
	return true
}

func main() {
	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}
	listener, err := net.Listen("tcp4", ":"+port)
	if err != nil {
		os.Exit(1)
	}
	defer listener.Close()
	for {
		connection, err := listener.Accept()
		if err != nil {
			return
		}
		serve(connection, ready)
	}
}

package main

import (
	"context"
	"flag"
	"fmt"
	"github.com/fLex0id/HyTr/hytr-link/internal/config"
	"github.com/fLex0id/HyTr/hytr-link/internal/identity"
	"github.com/fLex0id/HyTr/hytr-link/internal/link"
	"log"
	"os"
	"os/signal"
	"runtime/debug"
	"syscall"
	"time"
)

const version = "0.0.0-mvp"

func main() { os.Exit(run()) }
func run() int {
	log.SetFlags(log.LstdFlags | log.LUTC)
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: hytr-link version | keygen | check-config | run | status")
		return 78
	}
	switch os.Args[1] {
	case "version":
		if len(os.Args) != 2 {
			return 78
		}
		b, _ := debug.ReadBuildInfo()
		fmt.Printf("hytr-link %s wire=1 %s\n", version, b.GoVersion)
		for _, d := range b.Deps {
			if d.Path == "github.com/quic-go/quic-go" {
				fmt.Printf("%s %s\n", d.Path, d.Version)
			}
		}
		return 0
	case "keygen":
		f := flag.NewFlagSet("keygen", flag.ContinueOnError)
		role := f.String("role", "", "")
		pair := f.String("pair-id", "", "")
		out := f.String("out", "", "")
		if f.Parse(os.Args[2:]) != nil || f.NArg() != 0 || *out == "" {
			return 78
		}
		id, fp, x := identity.Generate(*role, *pair, *out)
		if x != nil {
			log.Print("keygen failed")
			return 78
		}
		fmt.Printf("pair_id=%s\nfingerprint=%s\n", id, fp)
		return 0
	case "status":
		if len(os.Args) != 2 {
			return 78
		}
		b, x := link.LocalStatus()
		if x != nil {
			log.Print("status unavailable")
			return 1
		}
		fmt.Println(string(b))
		return 0
	case "check-config", "run":
		f := flag.NewFlagSet(os.Args[1], flag.ContinueOnError)
		path := f.String("config", config.ConfigDir+"/config.json", "")
		if f.Parse(os.Args[2:]) != nil || f.NArg() != 0 {
			return 78
		}
		c, raw, x := config.Load(*path)
		if x != nil {
			log.Print("invalid or unsafe config")
			return 78
		}
		t, x := identity.Load(c)
		if x != nil {
			log.Print("invalid identity")
			return 78
		}
		var pw []byte
		if c.Role == "gateway" {
			pw, x = c.Secret()
			if x != nil {
				log.Print("invalid SOCKS credentials")
				return 78
			}
		}
		n, x := link.NewNode(c, t)
		if x != nil {
			log.Print("invalid node")
			return 78
		}
		if os.Args[1] == "check-config" {
			fmt.Println("configuration valid (offline; live guard not checked)")
			return 0
		}
		if x = config.CheckReceipt(c, raw); x != nil {
			log.Print("independent guard preflight missing or invalid")
			return 78
		}
		debug.SetMemoryLimit(128 << 20)
		ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, syscall.SIGINT)
		defer stop()
		// Either failing local service closes every listener and generation.
		type outcome struct {
			local bool
			err   error
		}
		done := make(chan outcome, 2)
		go func() { done <- outcome{true, n.IPC(ctx)} }()
		go func() { done <- outcome{false, n.Run(ctx, pw)} }()
		r := <-done
		stop()
		select {
		case r2 := <-done:
			if r.err != nil || r2.err != nil {
				log.Print("service setup or local resource failure")
				return 78
			}
			return 0
		case <-time.After(5 * time.Second):
			log.Print("shutdown deadline exceeded")
			return 1
		}
	default:
		return 78
	}
}

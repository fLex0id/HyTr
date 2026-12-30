package link

import (
	"context"
	"errors"
	"github.com/fLex0id/HyTr/hytr-link/internal/config"
	"github.com/fLex0id/HyTr/hytr-link/internal/phm"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
	"net"
	"os"
	"path/filepath"
	"sync"
	"syscall"
	"time"
)

func checkRuntime() error {
	for _, p := range []string{config.RuntimeDir, config.RuntimeDir + "/link"} {
		i, e := os.Lstat(p)
		if e != nil || !i.IsDir() || i.Mode().Perm()&0022 != 0 {
			return errors.New("unsafe runtime directory")
		}
		st, ok := i.Sys().(*syscall.Stat_t)
		if !ok {
			return errors.New("runtime owner")
		}
		want := uint32(0)
		if p != config.RuntimeDir {
			want = uint32(os.Geteuid())
		}
		if st.Uid != want {
			return errors.New("runtime owner")
		}
	}
	return nil
}
func (n *Node) IPC(ctx context.Context) error {
	if e := checkRuntime(); e != nil {
		return e
	}
	path := filepath.Join(config.RuntimeDir, "link", "link.sock")
	if _, e := os.Lstat(path); !os.IsNotExist(e) {
		return errors.New("existing IPC path")
	}
	l, e := net.ListenUnix("unix", &net.UnixAddr{Name: path, Net: "unix"})
	if e != nil {
		return e
	}
	l.SetUnlinkOnClose(false)
	i, e := os.Lstat(path)
	if e != nil {
		l.Close()
		return e
	}
	defer func() {
		l.Close()
		j, x := os.Lstat(path)
		if x == nil && os.SameFile(i, j) {
			os.Remove(path)
		}
	}()
	if e = os.Chmod(path, 0600); e != nil {
		return e
	}
	stop := context.AfterFunc(ctx, func() { l.Close() })
	defer stop()
	sem := make(chan struct{}, 4)
	var wg sync.WaitGroup
	defer wg.Wait()
	for {
		c, e := l.AcceptUnix()
		if e != nil {
			if ctx.Err() != nil {
				return nil
			}
			return e
		}
		select {
		case sem <- struct{}{}:
		default:
			c.Close()
			continue
		}
		wg.Add(1)
		go func() {
			defer wg.Done()
			defer func() { <-sem; c.Close() }()
			uid, x := phm.PeerUID(c)
			if x != nil || uid != 0 {
				return
			}
			d, stop := context.WithTimeout(ctx, 8*time.Second)
			defer stop()
			abort := context.AfterFunc(d, func() { c.Close() })
			defer abort()
			c.SetDeadline(time.Now().Add(8 * time.Second))
			t, b, x := wire.Read(c)
			if x != nil {
				return
			}
			switch t {
			case wire.StatusRequest:
				wire.Write(c, wire.StatusReply, n.Status())
			case wire.PHMReport:
				if n.c.Role != "gateway" {
					return
				}
				r, x := phm.ReportFrom(b, time.Now())
				if x != nil {
					return
				}
				if !n.c.PHM {
					wire.Write(c, wire.PHMAck, phm.Failure(r, 3))
					return
				}
				a, x := n.PHM(d, b)
				if x != nil {
					a = phm.Failure(r, 2)
				}
				wire.Write(c, wire.PHMAck, a)
			}
		}()
	}
}
func LocalStatus() ([]byte, error) {
	if os.Geteuid() != 0 {
		return nil, errors.New("status requires root")
	}
	p := config.RuntimeDir + "/link/link.sock"
	i, e := os.Lstat(p)
	if e != nil || i.Mode()&os.ModeSocket == 0 {
		return nil, errors.New("status socket unavailable")
	}
	st, ok := i.Sys().(*syscall.Stat_t)
	if !ok || st.Uid == 0 {
		return nil, errors.New("invalid status socket owner")
	}
	c, e := net.DialTimeout("unix", p, 2*time.Second)
	if e != nil {
		return nil, e
	}
	defer c.Close()
	uid, e := phm.PeerUID(c.(*net.UnixConn))
	if e != nil || uid != st.Uid {
		return nil, errors.New("status peer mismatch")
	}
	c.SetDeadline(time.Now().Add(8 * time.Second))
	if e = wire.Write(c, wire.StatusRequest, nil); e != nil {
		return nil, e
	}
	t, b, e := wire.Read(c)
	if e != nil || t != wire.StatusReply {
		return nil, wire.ErrInvalid
	}
	return b, nil
}

// Package transport is the small transport boundary used by the core.
package transport

import (
	"context"
	"errors"
	"io"
	"time"
)

type Stream interface {
	io.Reader
	io.Writer
	SetReadDeadline(time.Time) error
	SetWriteDeadline(time.Time) error
	CloseWrite() error
	Reset(uint64)
	Release()
	Priority(int8, bool)
}
type Peer struct {
	Fingerprint string
	Expires     time.Time
}
type Session interface {
	Context() context.Context
	Open(context.Context) (Stream, error)
	Accept(context.Context) (Stream, error)
	Send([]byte) error
	Receive(context.Context) ([]byte, error)
	Close(uint64) error
	Peer() Peer
}

var ErrMessageTooLarge = errors.New("transport message exceeds negotiated limit")

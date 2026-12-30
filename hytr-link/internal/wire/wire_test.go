package wire

import (
	"bytes"
	"encoding/hex"
	"net/netip"
	"testing"
)

func TestNormativeVectors(t *testing.T) {
	a := Addr{IP: netip.MustParseAddr("8.8.8.8"), Port: 53}
	logical := append(AppendAddr(nil, a), 0xab, 0xcd)
	f, e := MakeFragment(make([]byte, 0, MaxMessage), 1, 1, logical, 0)
	if e != nil || hex.EncodeToString(f) != "20000000000000000001000000000000000100000009000001080808080035abcd" {
		t.Fatalf("fragment %x %v", f, e)
	}
	a.Port = 443
	b := make([]byte, 8)
	Put64(b, 1)
	b = AppendAddr(b, a)
	var w bytes.Buffer
	if e = Write(&w, TCPOpen, b); e != nil || hex.EncodeToString(w.Bytes()) != "100000000000000f0000000000000001010808080801bb" {
		t.Fatalf("open %x %v", w.Bytes(), e)
	}
	typ, got, e := Read(&w)
	if e != nil || typ != TCPOpen || !bytes.Equal(got, b) {
		t.Fatal(typ, got, e)
	}
}
func TestFragmentBoundaries(t *testing.T) {
	for _, n := range []int{5, 1087, 1088, 1089, 4103, 65764} {
		x := make([]byte, n)
		for i := range x {
			x[i] = byte(i * 19)
		}
		dst := make([]byte, n)
		for i := Fragments(n) - 1; i >= 0; i-- {
			b, e := MakeFragment(make([]byte, 0, MaxMessage), 9, 7, x, i)
			if e != nil {
				t.Fatal(e)
			}
			f, e := ParseFragment(b)
			if e != nil || f.Assoc != 9 || f.Seq != 7 || f.Total != n || f.Index != i {
				t.Fatal(f, e)
			}
			copy(dst[i*ChunkSize:], f.Data)
			b[1] = 1
			if _, e = ParseFragment(b); e == nil {
				t.Fatal("flags")
			}
		}
		if !bytes.Equal(x, dst) {
			t.Fatal(n)
		}
	}
}
func TestMalformedAndWindow(t *testing.T) {
	for _, h := range []string{"0501000000000008", "0500000000000009", "ff00000000000000", "05000000ffffffff", "0500000000000008"} {
		b, _ := hex.DecodeString(h)
		if _, _, e := Read(bytes.NewReader(b)); e == nil {
			t.Fatal(h)
		}
	}
	w := NewWindow(16384)
	for _, n := range []uint64{1, 4, 3, 16384, 16385} {
		if !w.Mark(n) {
			t.Fatal(n)
		}
	}
	if w.Mark(1) || w.Mark(4) || w.Mark(0) || !w.Mark(2) {
		t.Fatal("duplicate/old/reorder")
	}
	if !w.Mark(1<<32) || w.Mark(16385) || !w.Mark(1<<32-1) {
		t.Fatal("large advance")
	}
}

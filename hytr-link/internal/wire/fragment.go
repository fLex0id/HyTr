package wire

import "errors"

const (
	FragmentHeader = 24
	ChunkSize      = 1088
	MaxMessage     = 1112
	MaxUserUDP     = 65507
	MaxLogical     = 65764
	MaxFragments   = 61
)

type Frag struct {
	Assoc, Seq uint64
	Total      int
	Index      int
	Data       []byte
}

func Fragments(n int) int { return (n + ChunkSize - 1) / ChunkSize }
func ParseFragment(b []byte) (Frag, error) {
	var f Frag
	if len(b) <= FragmentHeader || len(b) > MaxMessage || b[0] != Fragment || b[1] != 0 {
		return f, ErrInvalid
	}
	f = Frag{U64(b[2:]), U64(b[10:]), int(U32(b[18:])), int(U16(b[22:])), b[24:]}
	if f.Assoc == 0 || f.Seq == 0 || f.Total < 5 || f.Total > MaxLogical || f.Index >= Fragments(f.Total) || f.Index >= MaxFragments || len(f.Data) != min(ChunkSize, f.Total-f.Index*ChunkSize) {
		return Frag{}, ErrInvalid
	}
	return f, nil
}
func MakeFragment(dst []byte, id, seq uint64, logical []byte, index int) ([]byte, error) {
	if id == 0 || seq == 0 || len(logical) < 5 || len(logical) > MaxLogical || index < 0 || index >= Fragments(len(logical)) {
		return nil, ErrInvalid
	}
	if cap(dst) < MaxMessage {
		return nil, errors.New("fragment scratch too small")
	}
	start := index * ChunkSize
	end := min(start+ChunkSize, len(logical))
	b := dst[:FragmentHeader+end-start]
	b[0] = Fragment
	b[1] = 0
	Put64(b[2:], id)
	Put64(b[10:], seq)
	Put32(b[18:], uint32(len(logical)))
	Put16(b[22:], uint16(index))
	copy(b[24:], logical[start:end])
	return b, nil
}

package wire

// Window is a bounded ring bitmap. The owner serializes all access.
type Window struct {
	high uint64
	bits []uint64
	size uint64
}

func NewWindow(size uint64) *Window {
	if size == 0 || size%64 != 0 {
		panic("invalid bitmap size")
	}
	return &Window{bits: make([]uint64, size/64), size: size}
}
func (w *Window) Old(n uint64) bool { return n == 0 || (w.high >= w.size && n <= w.high-w.size) }
func (w *Window) Seen(n uint64) bool {
	if w.Old(n) || n > w.high {
		return false
	}
	i := n % w.size
	return w.bits[i/64]&(uint64(1)<<(i%64)) != 0
}
func (w *Window) Advance(n uint64) {
	if n <= w.high {
		return
	}
	d := n - w.high
	if d >= w.size {
		clear(w.bits)
	} else {
		for k := uint64(1); k <= d; k++ {
			i := (w.high + k) % w.size
			w.bits[i/64] &^= uint64(1) << (i % 64)
		}
	}
	w.high = n
}
func (w *Window) Mark(n uint64) bool {
	if w.Old(n) || w.Seen(n) {
		return false
	}
	w.Advance(n)
	i := n % w.size
	w.bits[i/64] |= uint64(1) << (i % 64)
	return true
}
func (w *Window) High() uint64 { return w.high }

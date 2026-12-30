package metrics

import (
	"strings"
	"sync/atomic"
)

const names = "session_established,session_closed,reconnect_attempts,auth_rejects,handshake_rejects,proto_errors,control_timeout,tcp_open_ok,tcp_open_fail,tcp_reset,tcp_user_tx_bytes,tcp_user_rx_bytes,udp_assoc_open,udp_assoc_closed,udp_target_open,udp_target_fail,udp_user_tx_packets,udp_user_tx_bytes,udp_user_rx_packets,udp_user_rx_bytes,udp_local_truncated,udp_bad_packet,udp_unknown_assoc,udp_policy_drop,udp_limit_drop,udp_queue_expired,udp_fragment_tx,udp_fragment_rx,udp_fragment_partial,udp_reassembly_expired,udp_reassembly_limit,udp_duplicate,udp_late,udp_socket_error,udp_transport_error,udp_send_stall,phm_sent,phm_ack,phm_fail,fd_active,tcp_active,udp_assoc_active,udp_target_active,queue_bytes,reassembly_bytes,resolver_fail,policy_denied,egress_unready,rtt_control_ms,udp_queue_full_tx,udp_queue_full_rx,udp_dns_deferred,udp_dns_released,udp_dns_timeout,udp_dns_failed,udp_dns_evicted,udp_reordered,udp_fragment_dup,udp_reassembly_conflict,udp_socket_timeout,udp_close_drop,queue_packets,queue_peak_packets,udp_send_stall_us"

var keys = strings.Split(names, ",")
var indices = func() map[string]int {
	m := make(map[string]int, len(keys))
	for i, k := range keys {
		m[k] = i
	}
	return m
}()

type M struct{ v [64]atomic.Uint64 }

func (m *M) Add(k string, n uint64) {
	i, ok := indices[k]
	if !ok {
		panic("unknown counter: " + k)
	}
	m.v[i].Add(n)
}
func (m *M) Inc(k string) { m.Add(k, 1) }
func (m *M) Set(k string, n uint64) {
	i, ok := indices[k]
	if !ok {
		panic("unknown gauge: " + k)
	}
	m.v[i].Store(n)
}
func (m *M) Max(k string, n uint64) {
	i := indices[k]
	for {
		old := m.v[i].Load()
		if n <= old || m.v[i].CompareAndSwap(old, n) {
			return
		}
	}
}
func (m *M) Snapshot() map[string]any {
	a := make(map[string]any, len(keys))
	for i, k := range keys {
		a[k] = m.v[i].Load()
	}
	return a
}

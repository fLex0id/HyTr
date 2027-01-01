#[cfg(test)]
mod udp_receive_regression {
    use super::*;
    use std::time::Duration;
    use tokio::time::timeout;

    const WAIT: Duration = Duration::from_secs(5);

    async fn association(
        mux: &mut UdpMultiplexer,
        peer: &UdpSocket,
        port: u16,
    ) -> (forwarder::UdpDatagramMeta, SocketAddr) {
        let destination = peer.local_addr().unwrap();
        let source = SocketAddr::new(destination.ip(), port);
        let meta = downstream::UdpDatagramMeta {
            source,
            destination,
            app_name: None,
        };
        mux.0.on_new_udp_connection(&meta).await.unwrap();
        mux.2.write(downstream::UdpDatagram {
            meta, payload: Bytes::from_static(b"probe"),
        }).await.unwrap();
        let mut probe = [0; 16];
        let (n, relay) = timeout(WAIT, peer.recv_from(&mut probe)).await.unwrap().unwrap();
        assert_eq!(&probe[..n], b"probe");
        (forwarder::UdpDatagramMeta { source, destination }, relay)
    }

    async fn receive(mux: &mut UdpMultiplexer) -> forwarder::UdpDatagram {
        match timeout(WAIT, mux.1.read()).await.unwrap().unwrap() {
            forwarder::UdpDatagramReadStatus::Read(d) => d,
            x => panic!("unexpected UDP status: {:?}", x),
        }
    }

    fn patterned(n: usize, seed: usize) -> Vec<u8> {
        (0..n).map(|i| (i.wrapping_mul(31).wrapping_add(seed)) as u8).collect()
    }

    async fn boundaries(ip: &str, max_payload: usize) {
        let context = Arc::new(core::Context::default());
        let peer = UdpSocket::bind(ip).await.unwrap();
        let mut mux = make_multiplexer(context, log_utils::IdChain::empty()).unwrap();
        let (meta, relay) = association(&mut mux, &peer, 31901).await;
        // A cancelled pending read must not consume a later packet or retain a stale borrow.
        assert!(timeout(Duration::from_millis(10), mux.1.read()).await.is_err());
        let mut held = Vec::new();
        for (i, n) in [max_payload, 0, 1, 1060, 17, max_payload, 3, 0, 4096, 1060].into_iter().enumerate() {
            let payload = patterned(n, 23 + i);
            assert_eq!(peer.send_to(&payload, relay).await.unwrap(), n);
            let d = receive(&mut mux).await;
            assert_eq!(d.meta, meta.reversed());
            assert_eq!(d.payload.as_ref(), payload.as_slice());
            // Keep all previous payload allocations live across future reads.
            held.push((d.payload, payload));
            for (p, want) in &held { assert_eq!(p.as_ref(), want.as_slice()); }
        }
        // Two separate datagrams must stay separate; no leftover trailing bytes.
        assert_eq!(peer.send_to(b"one", relay).await.unwrap(), 3);
        assert_eq!(peer.send_to(b"two-two", relay).await.unwrap(), 7);
        assert_eq!(receive(&mut mux).await.payload.as_ref(), b"one");
        assert_eq!(receive(&mut mux).await.payload.as_ref(), b"two-two");
        mux.0.on_connection_closed(&meta.reversed());
        assert!(timeout(Duration::from_millis(10), mux.1.read()).await.is_err());
        // Dropping source/shared/sink must not invalidate previously returned Bytes.
        drop(mux);
        for (p, want) in &held { assert_eq!(p.as_ref(), want.as_slice()); }
    }

    #[tokio::test]
    async fn ipv4_boundaries_and_retained_payloads() {
        boundaries("127.0.0.1:0", 65507).await;
    }

    #[tokio::test]
    async fn ipv6_boundaries_and_retained_payloads() {
        boundaries("[::1]:0", net_utils::MAX_UDP_PAYLOAD_SIZE).await;
    }

    #[tokio::test]
    async fn ipv6_existing_receive_ceiling() {
        // The upstream cap is 65508, not the physical IPv6 UDP maximum of 65527.
        // Preserve the existing behavior; separately disclose truncation as baseline.
        let peer = UdpSocket::bind("[::1]:0").await.unwrap();
        let mut mux = make_multiplexer(Arc::new(core::Context::default()), log_utils::IdChain::empty()).unwrap();
        let (meta, relay) = association(&mut mux, &peer, 31902).await;
        let payload = patterned(65527, 85);
        assert_eq!(peer.send_to(&payload, relay).await.unwrap(), 65527);
        let d = receive(&mut mux).await;
        assert_eq!(d.meta, meta.reversed());
        assert_eq!(d.payload.as_ref(), &payload[..net_utils::MAX_UDP_PAYLOAD_SIZE]);
        assert_eq!(peer.send_to(b"next", relay).await.unwrap(), 4);
        assert_eq!(receive(&mut mux).await.payload.as_ref(), b"next");
        println!("TT_EDGE ipv6 physical=65527 existing_receive_capacity=65508 behavior=truncated_unchanged");
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn interleaved_associations_and_source_cancel() {
        let peer_a = UdpSocket::bind("127.0.0.1:0").await.unwrap();
        let peer_b = UdpSocket::bind("127.0.0.1:0").await.unwrap();
        let mut mux = make_multiplexer(Arc::new(core::Context::default()), log_utils::IdChain::empty()).unwrap();
        let (ma, ra) = association(&mut mux, &peer_a, 31903).await;
        let (mb, rb) = association(&mut mux, &peer_b, 31904).await;
        for i in 0..32 {
            let a = patterned(1060 + i, 11 + i);
            let b = patterned(if i % 2 == 0 { 0 } else { 23 }, 100 + i);
            let (sa, sb) = tokio::join!(peer_a.send_to(&a, ra), peer_b.send_to(&b, rb));
            assert_eq!(sa.unwrap(), a.len());
            assert_eq!(sb.unwrap(), b.len());
            let x = receive(&mut mux).await;
            let y = receive(&mut mux).await;
            let (x, y) = if x.meta == ma.reversed() { (x, y) } else { (y, x) };
            assert_eq!(x.meta, ma.reversed());
            assert_eq!(y.meta, mb.reversed());
            assert_eq!(x.payload.as_ref(), a.as_slice());
            assert_eq!(y.payload.as_ref(), b.as_slice());
        }
        mux.0.on_connection_closed(&ma.reversed());
        assert!(timeout(Duration::from_millis(10), mux.1.read()).await.is_err());
        assert_eq!(peer_b.send_to(b"still-live", rb).await.unwrap(), 10);
        let d = receive(&mut mux).await;
        assert_eq!(d.meta, mb.reversed());
        assert_eq!(d.payload.as_ref(), b"still-live");
        mux.0.on_connection_closed(&mb.reversed());
        drop(mux.2);
        let e = timeout(WAIT, mux.1.read()).await.unwrap().unwrap_err();
        assert_eq!(e.kind(), ErrorKind::UnexpectedEof);
    }

    #[cfg(target_os = "linux")]
    fn snapshot(stage: &str, n: usize) {
        let smaps = std::fs::read_to_string("/proc/self/smaps_rollup").unwrap();
        let status = std::fs::read_to_string("/proc/self/status").unwrap();
        let field = |s: &str, key: &str| s.lines().find(|l| l.starts_with(key)).unwrap().split_whitespace().nth(1).unwrap().parse::<usize>().unwrap();
        let fd = std::fs::read_dir("/proc/self/fd").unwrap().count();
        println!("TT_MEMORY stage={} mux={} rss_kib={} pss_kib={} vmsize_kib={} fd={}", stage, n, field(&smaps, "Rss:"), field(&smaps, "Pss:"), field(&status, "VmSize:"), fd);
    }

    #[cfg(target_os = "linux")]
    #[tokio::test]
    #[ignore = "explicit bounded memory measurement; run in its own test process"]
    async fn idle_multiplexer_memory() {
        const N: usize = 1024;
        let context = Arc::new(core::Context::default());
        let peer = UdpSocket::bind("127.0.0.1:0").await.unwrap();
        snapshot("initial", 0);
        let mut muxes = Vec::with_capacity(N);
        for _ in 0..N {
            muxes.push(make_multiplexer(context.clone(), log_utils::IdChain::empty()).unwrap());
        }
        snapshot("cold_no_assoc", N);
        let mut assoc = Vec::with_capacity(N);
        for (i, mux) in muxes.iter_mut().enumerate() {
            assoc.push(association(mux, &peer, 33000 + i as u16).await);
        }
        snapshot("cold_assoc", N);
        for ((meta, relay), mux) in assoc.iter().zip(muxes.iter_mut()) {
            assert_eq!(peer.send_to(b"x", relay).await.unwrap(), 1);
            let d = receive(mux).await;
            assert_eq!(d.meta, meta.reversed());
            assert_eq!(d.payload.as_ref(), b"x");
        }
        tokio::time::sleep(Duration::from_secs(3)).await;
        snapshot("idle_after_1b", N);
        let large = patterned(65507, 122);
        for ((meta, relay), mux) in assoc.iter().zip(muxes.iter_mut()) {
            assert_eq!(peer.send_to(&large, relay).await.unwrap(), large.len());
            let d = receive(mux).await;
            assert_eq!(d.meta, meta.reversed());
            assert_eq!(d.payload.as_ref(), large.as_slice());
        }
        tokio::time::sleep(Duration::from_secs(3)).await;
        snapshot("idle_after_max", N);
        for ((meta, _), mux) in assoc.iter().zip(muxes.iter_mut()) {
            mux.0.on_connection_closed(&meta.reversed());
        }
        snapshot("assoc_closed_mux_alive", N);
        drop(muxes);
        drop(assoc);
        tokio::time::sleep(Duration::from_secs(1)).await;
        snapshot("all_dropped", 0);
    }
}

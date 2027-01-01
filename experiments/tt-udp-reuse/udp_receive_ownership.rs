#[cfg(test)]
mod udp_receive_ownership {
    use crate::forwarder::UdpDatagramPipeShared;
    use super::*;
    use std::time::Duration;
    use tokio::time::timeout;

    #[tokio::test]
    async fn lazy_storage_wouldblock_and_cleanup() {
        let context = Arc::new(core::Context::default());
        let shared = Arc::new(MultiplexerShared {
            connections: Mutex::new(Default::default()),
            context,
        });
        let (_wake_tx, wake_rx) = sync::mpsc::channel(1);
        let mut source = MultiplexerSource {
            shared: shared.clone(),
            wake_rx,
            pending_closures: Default::default(),
            receive_buffer: Vec::new(),
            parent_id_chain: log_utils::IdChain::empty(),
        };
        let peer = UdpSocket::bind("127.0.0.1:0").await.unwrap();
        let meta = forwarder::UdpDatagramMeta {
            source: "127.0.0.1:32001".parse().unwrap(),
            destination: peer.local_addr().unwrap(),
        };
        assert_eq!(source.receive_buffer.capacity(), 0);
        assert!(source.read_pending_socket(&meta).is_none());
        assert_eq!(source.receive_buffer.capacity(), 0);
        shared.on_new_udp_connection(&downstream::UdpDatagramMeta {
            source: meta.source,
            destination: meta.destination,
            app_name: None,
        }).await.unwrap();
        let socket = shared.connections.lock().unwrap().get(&meta).unwrap().socket.clone();
        let relay = socket.local_addr().unwrap();
        let weak = Arc::downgrade(&socket);
        // No incoming datagram: actual nonblocking call returns WouldBlock.
        assert!(source.read_pending_socket(&meta).is_none());
        assert_eq!(source.receive_buffer.len(), 0);
        let cap = source.receive_buffer.capacity();
        assert_eq!(cap, net_utils::MAX_UDP_PAYLOAD_SIZE);
        let ptr = source.receive_buffer.as_ptr();
        let mut held = Vec::new();
        for payload in [&b"long payload"[..], &b""[..], &b"x"[..]] {
            assert_eq!(peer.send_to(payload, relay).await.unwrap(), payload.len());
            let d = timeout(Duration::from_secs(5), async {
                loop {
                    socket.readable().await.unwrap();
                    if let Some(d) = source.read_pending_socket(&meta) { break d; }
                }
            }).await.unwrap();
            let forwarder::UdpDatagramReadStatus::Read(d) = d else { panic!("expected Read"); };
            assert_eq!(d.payload.as_ref(), payload);
            assert_eq!(source.receive_buffer.capacity(), cap);
            assert_eq!(source.receive_buffer.as_ptr(), ptr);
            if !payload.is_empty() {
                assert_ne!(d.payload.as_ptr(), ptr);
            }
            held.push(d.payload);
            assert!(source.read_pending_socket(&meta).is_none());
            assert_eq!(source.receive_buffer.len(), 0);
        }
        // Unchanged error path retires a connection and reports its metadata once.
        source.on_socket_error(&meta, io::Error::from(ErrorKind::ConnectionReset));
        assert!(shared.connections.lock().unwrap().is_empty());
        drop(socket);
        assert!(weak.upgrade().is_none());
        let event = datagram_pipe::Source::read(&mut source).await.unwrap();
        match event {
            forwarder::UdpDatagramReadStatus::UdpClose(m, e) => {
                assert_eq!(m, meta);
                assert_eq!(e.kind(), ErrorKind::ConnectionReset);
            }
            _ => panic!("missing socket closure"),
        }
        assert!(source.pending_closures.is_empty());
        drop(source);
        assert_eq!(held[0].as_ref(), b"long payload");
        assert_eq!(held[1].as_ref(), b"");
        assert_eq!(held[2].as_ref(), b"x");
    }
}

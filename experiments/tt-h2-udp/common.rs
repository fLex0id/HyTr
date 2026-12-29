use super::*;
use crate::datagram_pipe::SendStatus;
use crate::http_codec::DroppingSink;
use futures::FutureExt;
use tokio::time::Instant;

const WINDOW: usize = 1024;

struct Pair {
    sink: RespondStream,
    rx: RecvStream,
    request: SendStream<Bytes>,
    client: tokio::task::JoinHandle<Result<(), h2::Error>>,
}

async fn pair(used: usize) -> Pair {
    let (a, b) = tokio::io::duplex(16 * WINDOW);
    let (mut client, driver) = h2::client::Builder::new()
        .initial_window_size(WINDOW as u32)
        .handshake::<_, Bytes>(a)
        .await
        .unwrap();
    let client_task = tokio::spawn(driver);
    let req = http::Request::builder()
        .uri("https://example.test/udp")
        .body(())
        .unwrap();
    let (response, request) = client.send_request(req, false).unwrap();
    let mut server = h2::server::handshake(b).await.unwrap();
    let (incoming, mut respond) = server.accept().await.unwrap().unwrap();
    let mut tx = respond.send_response(http::Response::new(()), false).unwrap();
    tokio::spawn(async move {
        let _incoming = incoming;
        let _ = server.accept().await;
    });
    let mut rx = response.await.unwrap().into_body();
    if used > 0 {
        tx.send_data(Bytes::from(vec![0; used]), false).unwrap();
        assert_eq!(rx.data().await.unwrap().unwrap().len(), used);
    }
    Pair {
        sink: RespondStream {
            tx,
            id: log_utils::IdItem::new("test {}", 1).into(),
        },
        rx,
        request,
        client: client_task,
    }
}

fn packet() -> Bytes {
    Bytes::from(vec![0xa5; WINDOW])
}

#[tokio::test(start_paused = true)]
async fn synchronous_path_drops_immediately_on_short_credit() {
    let mut p = pair(WINDOW / 2).await;
    let start = Instant::now();
    assert!(matches!(p.sink.write(packet()).unwrap(), SendStatus::Dropped));
    assert_eq!(start.elapsed(), std::time::Duration::ZERO);
    assert!(p.rx.data().now_or_never().is_none());
    drop((p.request, p.client));
}

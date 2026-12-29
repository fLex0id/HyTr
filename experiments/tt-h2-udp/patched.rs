use tokio::time::{sleep, Duration};

async fn one_packet(rx: &mut RecvStream) {
    let got = tokio::time::timeout(Duration::from_millis(20), rx.data())
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    assert_eq!(got, packet());
    rx.flow_control().release_capacity(WINDOW).unwrap();
    sleep(Duration::from_millis(1)).await;
    assert!(rx.data().now_or_never().is_none());
}

#[tokio::test(start_paused = true)]
async fn sufficient_credit_sends_immediately() {
    let mut p = pair(0).await;
    let start = Instant::now();
    assert!(matches!(p.sink.write_udp(packet()).await.unwrap(), SendStatus::Sent));
    assert_eq!(start.elapsed(), Duration::ZERO);
    one_packet(&mut p.rx).await;
}

#[tokio::test(start_paused = true)]
async fn temporary_deficit_wakes_and_sends_once() {
    let mut p = pair(WINDOW / 2).await;
    let start = Instant::now();
    let mut write = p.sink.write_udp(packet());
    assert!(futures::poll!(&mut write).is_pending());
    sleep(Duration::from_millis(1)).await;
    p.rx.flow_control().release_capacity(WINDOW / 2).unwrap();
    assert!(matches!(write.await.unwrap(), SendStatus::Sent));
    assert!(start.elapsed() < UDP_CAPACITY_WAIT);
    one_packet(&mut p.rx).await;
}

#[tokio::test(start_paused = true)]
async fn partial_grant_never_sends_a_prefix() {
    let mut p = pair(WINDOW).await;
    let mut write = p.sink.write_udp(packet());
    assert!(futures::poll!(&mut write).is_pending());
    p.rx.flow_control().release_capacity(WINDOW / 2).unwrap();
    sleep(Duration::from_millis(1)).await;
    assert!(futures::poll!(&mut write).is_pending());
    assert!(p.rx.data().now_or_never().is_none());
    p.rx.flow_control().release_capacity(WINDOW / 2).unwrap();
    assert!(matches!(write.await.unwrap(), SendStatus::Sent));
    one_packet(&mut p.rx).await;
}

#[tokio::test(start_paused = true)]
async fn permanent_deficit_drops_and_never_sends_late() {
    let mut p = pair(WINDOW).await;
    let start = Instant::now();
    assert!(matches!(p.sink.write_udp(packet()).await.unwrap(), SendStatus::Dropped));
    assert_eq!(start.elapsed(), UDP_CAPACITY_WAIT);
    p.rx.flow_control().release_capacity(WINDOW).unwrap();
    sleep(Duration::from_millis(1)).await;
    assert_eq!(p.sink.tx.capacity(), 0);
    assert!(p.rx.data().now_or_never().is_none());
    assert!(matches!(p.sink.write_udp(packet()).await.unwrap(), SendStatus::Sent));
    one_packet(&mut p.rx).await;
}

#[tokio::test(start_paused = true)]
async fn partial_update_does_not_restart_the_budget() {
    let mut p = pair(WINDOW).await;
    let start = Instant::now();
    let mut write = p.sink.write_udp(packet());
    assert!(futures::poll!(&mut write).is_pending());
    sleep(Duration::from_millis(3)).await;
    p.rx.flow_control().release_capacity(WINDOW / 2).unwrap();
    assert!(matches!(write.await.unwrap(), SendStatus::Dropped));
    assert_eq!(start.elapsed(), UDP_CAPACITY_WAIT);
    assert_eq!(p.sink.tx.capacity(), 0);
    p.sink.tx.reserve_capacity(WINDOW);
    assert_eq!(p.sink.tx.capacity(), WINDOW / 2);
    assert!(p.rx.data().now_or_never().is_none());
}

#[tokio::test(start_paused = true)]
async fn cancelling_releases_assigned_and_outstanding_credit() {
    let mut p = pair(WINDOW / 2).await;
    let mut write = p.sink.write_udp(packet());
    assert!(futures::poll!(&mut write).is_pending());
    drop(write);
    assert_eq!(p.sink.tx.capacity(), 0);
    p.rx.flow_control().release_capacity(WINDOW / 2).unwrap();
    sleep(Duration::from_millis(1)).await;
    assert_eq!(p.sink.tx.capacity(), 0);
    assert!(p.rx.data().now_or_never().is_none());
    assert!(matches!(p.sink.write_udp(packet()).await.unwrap(), SendStatus::Sent));
    one_packet(&mut p.rx).await;
}

#[tokio::test(start_paused = true)]
async fn stream_reset_ends_wait_with_error() {
    let mut p = pair(WINDOW).await;
    let start = Instant::now();
    let mut write = p.sink.write_udp(packet());
    assert!(futures::poll!(&mut write).is_pending());
    p.request.send_reset(Reason::CANCEL);
    assert!(write.await.is_err());
    assert!(start.elapsed() < UDP_CAPACITY_WAIT);
    assert_eq!(p.sink.tx.capacity(), 0);
}

#[tokio::test(start_paused = true)]
async fn transport_close_ends_wait_with_error() {
    let mut p = pair(WINDOW).await;
    let start = Instant::now();
    let mut write = p.sink.write_udp(packet());
    assert!(futures::poll!(&mut write).is_pending());
    p.client.abort();
    let _ = p.client.await;
    assert!(write.await.is_err());
    assert!(start.elapsed() < UDP_CAPACITY_WAIT);
    assert_eq!(p.sink.tx.capacity(), 0);
}

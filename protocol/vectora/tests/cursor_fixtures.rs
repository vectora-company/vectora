use vectora_protocol::StreamCursor;

#[test]
fn stream_cursors_match_wire_examples() {
    let cursors: Vec<StreamCursor> =
        serde_json::from_str(include_str!("../fixtures/stream-cursors.json")).unwrap();
    for (index, cursor) in cursors.iter().enumerate() {
        assert_eq!(cursor.seq, index as u64 + 1);
        assert_eq!(cursor.event_id, format!("run-9:{}", cursor.seq));
    }
}

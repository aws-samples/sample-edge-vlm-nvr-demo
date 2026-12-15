import time
from ring_buffer import Mp4RingBuffer


def test_push_and_slice_returns_chunks_in_window():
    rb = Mp4RingBuffer(max_chunks=12)
    t0 = time.time()
    for i in range(10):
        rb.push(f"chunk{i}".encode(), t0 + i)
    chunks = rb.slice_window(t0 + 2, t0 + 5)
    payload = rb.concat(chunks)
    assert b"chunk2" in payload
    assert b"chunk5" in payload
    assert b"chunk6" not in payload


def test_push_evicts_oldest_when_full():
    rb = Mp4RingBuffer(max_chunks=3)
    for i in range(5):
        rb.push(f"c{i}".encode(), float(i))
    chunks = rb.slice_window(0.0, 5.0)
    payload = rb.concat(chunks)
    # c1 rolled out of the deque; c0 is the pinned fMP4 init segment that
    # concat() always prepends so the clip keeps its moov atom.
    assert payload.startswith(b"c0")
    assert b"c1" not in payload
    assert b"c4" in payload


def test_slice_window_empty_when_no_match():
    rb = Mp4RingBuffer(max_chunks=12)
    rb.push(b"a", 100.0)
    chunks = rb.slice_window(0.0, 50.0)
    assert chunks == []

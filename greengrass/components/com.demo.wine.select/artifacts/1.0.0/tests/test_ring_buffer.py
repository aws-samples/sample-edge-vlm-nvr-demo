"""Mp4RingBuffer — same contract as the street.analyze copy: the first push
is the fMP4 init segment (ftyp+moov) and concat() always prepends it so a
sliced clip keeps its container header.
"""
from ring_buffer import Mp4RingBuffer


def test_slice_returns_chunks_in_window():
    rb = Mp4RingBuffer(max_chunks=12)
    for i in range(10):
        rb.push(f"chunk{i}".encode(), 100.0 + i)
    payload = rb.concat(rb.slice_window(102.0, 105.0))
    assert b"chunk2" in payload
    assert b"chunk5" in payload
    assert b"chunk6" not in payload


def test_init_segment_pinned_after_eviction():
    rb = Mp4RingBuffer(max_chunks=3)
    for i in range(5):
        rb.push(f"c{i}".encode(), float(i))
    payload = rb.concat(rb.slice_window(0.0, 5.0))
    assert payload.startswith(b"c0")   # init segment prepended
    assert b"c1" not in payload        # rolled out of the deque
    assert b"c4" in payload


def test_no_double_prepend_when_init_in_slice():
    rb = Mp4RingBuffer(max_chunks=12)
    rb.push(b"init", 0.0)
    rb.push(b"frag", 1.0)
    payload = rb.concat(rb.slice_window(0.0, 2.0))
    assert payload == b"initfrag"


def test_empty_slice_returns_empty_bytes():
    rb = Mp4RingBuffer(max_chunks=12)
    rb.push(b"a", 100.0)
    assert rb.concat(rb.slice_window(0.0, 50.0)) == b""

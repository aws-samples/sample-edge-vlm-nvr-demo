"""_Mp4FragProducer._read_atoms — ISO BMFF atom framing.

Reading by atom (not fixed-size chunks) is what keeps NAL units intact;
a corrupted moof/mdat boundary makes Pegasus reject the clip.
"""
import io

from wine_select import _Mp4FragProducer


def _atom(atype: bytes, payload: bytes = b"") -> bytes:
    size = 8 + len(payload)
    return size.to_bytes(4, "big") + atype + payload


def test_yields_each_atom_with_type():
    stream = io.BytesIO(
        _atom(b"ftyp", b"isom") + _atom(b"moov", b"x" * 20) + _atom(b"mdat", b"y" * 5)
    )
    atoms = list(_Mp4FragProducer._read_atoms(stream))
    assert [t for t, _ in atoms] == [b"ftyp", b"moov", b"mdat"]
    # bytes round-trip: header + payload preserved exactly
    assert atoms[0][1] == _atom(b"ftyp", b"isom")


def test_truncated_header_stops_cleanly():
    stream = io.BytesIO(_atom(b"ftyp") + b"\x00\x00")  # dangling partial header
    atoms = list(_Mp4FragProducer._read_atoms(stream))
    assert [t for t, _ in atoms] == [b"ftyp"]


def test_truncated_payload_stops_cleanly():
    full = _atom(b"mdat", b"z" * 100)
    stream = io.BytesIO(full[:-10])  # payload cut short
    assert list(_Mp4FragProducer._read_atoms(stream)) == []


def test_extended_64bit_size_atom():
    payload = b"p" * 10
    largesize = (16 + len(payload)).to_bytes(8, "big")
    atom = (1).to_bytes(4, "big") + b"mdat" + largesize + payload
    stream = io.BytesIO(atom)
    atoms = list(_Mp4FragProducer._read_atoms(stream))
    assert len(atoms) == 1
    assert atoms[0][0] == b"mdat"
    assert atoms[0][1] == atom


def test_empty_stream_yields_nothing():
    assert list(_Mp4FragProducer._read_atoms(io.BytesIO(b""))) == []

from stratacam import frame, camera, REGIONS

def test_frame_size():
    assert len(frame(1.5)) == 1080 * 1920 * 3

def test_camera():
    c = camera(9.0)
    assert c["bg"] > 1.25

def test_regions():
    assert len(REGIONS) >= 5

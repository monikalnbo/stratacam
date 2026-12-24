"""Write your own script and call stratacam."""
from stratacam import render_video

if __name__ == "__main__":
    out = render_video("my-video.mp4")
    print("done", out)

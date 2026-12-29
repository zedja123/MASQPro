# Videos of replays

On Linux, the client can write a replay as images instead of playing it for someone:

```sh
mkfifo frames
ffmpeg -f image2pipe -c:v ppm -framerate 30 -i frames -pix_fmt yuv420p replay.mp4 &
MASQPro -C <folder of the game> -render-replay <absolute path>/duel.yrpX -render-to <absolute path>/frames
```

It closes after the last frame. The exit code is 0 if the replay was shown to its end. The Discord bot uses this for
`/replay` (`videos/` in Multirole).

- **Time:** the animations follow the frames, 30 for each second, not the clock. A slow computer needs longer, but the video
  is the same. While a card image is loaded or downloaded, the video stands still (`gframe/replay_video.cpp`).
- **Information panel:** shows the last card that was activated or Summoned.
- **Windows that wait for the player** close after 1.5 seconds.
- **Settings:** `driver_type = opengl` is needed. `vsync = 0` and `maxFPS = -1` make it as fast as the computer can.
  Without a screen: `Xvfb`, and `LIBGL_ALWAYS_SOFTWARE=1`.
- Only `.yrpX` files. There is no sound.

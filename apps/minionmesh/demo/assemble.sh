#!/bin/bash
# Assemble demo/minionmesh-demo.mp4: one still frame per narration segment.
# Segment durations (ffprobe): 25.200 19.512 26.568 25.560 21.048 25.272 11.952
set -e
cd "$(dirname "$0")"
DURS=(25.800 20.112 27.168 26.160 21.648 25.872 12.552)
for i in 1 2 3 4 5 6 7; do
  ffmpeg -y -v error -loop 1 -i frames/f$i.png -i audio/seg$i.mp3 \
    -c:v libx264 -pix_fmt yuv420p -r 30 -c:a aac -b:a 128k \
    -t ${DURS[$((i-1))]} -af "apad=whole_dur=${DURS[$((i-1))]}" clip$i.mp4
done
printf "file 'clip1.mp4'\nfile 'clip2.mp4'\nfile 'clip3.mp4'\nfile 'clip4.mp4'\nfile 'clip5.mp4'\nfile 'clip6.mp4'\nfile 'clip7.mp4'\n" > concat.txt
ffmpeg -y -v error -f concat -safe 0 -i concat.txt -c copy minionmesh-demo.mp4
rm -f clip*.mp4 concat.txt

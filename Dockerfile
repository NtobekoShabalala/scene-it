# The online matcher (sceneit/online.py), as Vercel builds and runs it. Not needed on your own computer:
# there it is `sceneit serve`.
#
# Try it here:  docker build -t matcher . && docker run -p 8080:8080 -e SUPABASE_URL=… -e SUPABASE_KEY=… -e SCAN_KEY=… matcher

# Ubuntu 24.04 for its ffmpeg, 6.1.1: with it, the 45 test clips got the same answers as on the Mac. Its Python is 3.12,
# not the project's 3.15, because numpy 2.2.5 has no ready-made package for 3.15.
FROM ubuntu:24.04 AS base
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates ffmpeg python3-venv xz-utils \
    && rm -rf /var/lib/apt/lists/*

FROM base AS index
# Made by scripts/pack_online_index.py, which prints these fingerprints, and kept on the branch matcher-index.
# A new index is a new commit there: its id goes here, with the new fingerprints.
ARG INDEX=https://raw.githubusercontent.com/NtobekoShabalala/scene-it/149d45bfb14d33b967d8263db5b9f5a580d6242c
WORKDIR /index
ADD $INDEX/audio_index.db.xz $INDEX/video_index.db.xz ./
RUN xz --decompress *.xz \
    && echo "c20a48115dbbe02d1da6f577e7c5347a41e3b4b8d8adf16c85d5b9d16ba702c5  audio_index.db" > fingerprints \
    && echo "fcae119a726f05694ebcd612aa3912cb8f289527e1dabf6747920acd95d3045c  video_index.db" >> fingerprints \
    && sha256sum --check fingerprints \
    && chmod 644 audio_index.db video_index.db

FROM base
WORKDIR /app
COPY requirements.txt ./
# The versions are requirements.txt's. OpenCV's "headless" package is the same code without windows, for a server.
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir --constraint requirements.txt \
        numpy scipy fastapi uvicorn python-multipart opencv-python-headless==4.11.0.86
# Visitors' files are read by these two in place of ffmpeg and ffprobe: only ordinary video files, only from the disk,
# and at most 25 s of processor time each.
COPY docker/ffmpeg docker/ffprobe /usr/local/bin/
COPY sceneit ./sceneit
COPY --from=index /index/audio_index.db /index/video_index.db ./data/online/
RUN useradd --system visitor
USER visitor
ENV PYTHONUNBUFFERED=1 PORT=8080
EXPOSE 8080
CMD ["/venv/bin/python", "-m", "sceneit.online"]

ARCH ?= amd64

.PHONY: all clean

all: bin/ffmpeg

bin/ffmpeg:
	@echo "Downloading static ffmpeg binary ($(ARCH))..."
	@mkdir -p bin /tmp/ffmpeg-layer-build
	@curl -fsSL "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-$(ARCH)-static.tar.xz" \
	    -o /tmp/ffmpeg-layer-build/ffmpeg.tar.xz
	@tar -xJf /tmp/ffmpeg-layer-build/ffmpeg.tar.xz -C /tmp/ffmpeg-layer-build/
	@find /tmp/ffmpeg-layer-build -maxdepth 2 -name 'ffmpeg' -type f \
	    | head -1 | xargs -I{} cp {} bin/ffmpeg
	@rm -rf /tmp/ffmpeg-layer-build
	@chmod +x bin/ffmpeg
	@echo "Done: $$(bin/ffmpeg -version 2>&1 | head -1)"

clean:
	rm -rf bin/

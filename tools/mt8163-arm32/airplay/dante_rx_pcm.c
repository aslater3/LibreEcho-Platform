/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Convert Inferno's S32_LE stereo stream to the engine's S16_LE media bus. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

/* 10 ms at 48 kHz. A converted block fits in a Linux atomic FIFO write. */
#define BLOCK_FRAMES 480
#define TAIL_BLOCKS 10

static int bridge(int fd)
{
	uint8_t input[BLOCK_FRAMES * 8];
	uint8_t output[BLOCK_FRAMES * 4];
	size_t pending = 0;
	unsigned int tail = 0;
	int congested = 0;

	for (;;) {
		ssize_t n = read(STDIN_FILENO, input + pending,
				 sizeof(input) - pending);
		int audible = 0;
		size_t i;

		if (n < 0 && errno == EINTR)
			continue;
		if (n < 0) {
			perror("dante-rx: read PCM");
			return 1;
		}
		if (n == 0) {
			fprintf(stderr, "dante-rx: receiver stopped producing PCM\n");
			return 1;
		}
		pending += (size_t)n;
		if (pending < sizeof(input))
			continue;
		pending = 0;

		for (i = 0; i < sizeof(output); i += 2) {
			output[i] = input[i * 2 + 2];
			output[i + 1] = input[i * 2 + 3];
			audible |= output[i] | output[i + 1];
		}
		if (audible)
			tail = TAIL_BLOCKS;
		else if (tail)
			--tail;
		else
			continue;

		do {
			n = write(fd, output, sizeof(output));
		} while (n < 0 && errno == EINTR);
		if (n < 0 && errno == EAGAIN) {
			/* Never block the network receiver or accumulate stale audio. */
			if (!congested)
				fprintf(stderr, "dante-rx: mixer backed up; dropping PCM\n");
			congested = 1;
			continue;
		}
		if (n != (ssize_t)sizeof(output)) {
			fprintf(stderr, "dante-rx: audio engine FIFO closed or short write\n");
			return 1;
		}
		congested = 0;
	}
}

int main(int argc, char **argv)
{
	struct stat st;
	int fd, result;

	if (argc != 2) {
		fprintf(stderr, "usage: %s <dante-media.pcm FIFO>\n", argv[0]);
		return 2;
	}
	fd = open(argv[1], O_WRONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0) {
		perror("dante-rx: open engine FIFO");
		return 1;
	}
	if (fstat(fd, &st) < 0 || !S_ISFIFO(st.st_mode) ||
	    flock(fd, LOCK_EX | LOCK_NB) < 0) {
		fprintf(stderr, "dante-rx: expected an idle engine FIFO\n");
		close(fd);
		return 1;
	}
	signal(SIGPIPE, SIG_IGN);
	result = bridge(fd);
	close(fd);
	return result;
}

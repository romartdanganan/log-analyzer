# Builds the C log parser.
#   make        build it
#   make run    build it and read the example log
#   make debug  build it with checks for memory mistakes (used by the tests in CI)

CC = gcc
CFLAGS = -std=c11 -Wall -Wextra -O2
SRC = src/parser.c
OUT = build/parser

all: $(OUT)

$(OUT): $(SRC)
	mkdir -p build
	$(CC) $(CFLAGS) $(SRC) -o $(OUT)

debug:
	mkdir -p build
	$(CC) $(CFLAGS) -g -fsanitize=address,undefined -fno-sanitize-recover=all $(SRC) -o $(OUT)

run: all
	./$(OUT) ../logs/web-shop.log

clean:
	rm -rf build

.PHONY: all debug run clean

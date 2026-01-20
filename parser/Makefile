# Makefile for the C log parser
# Automates compilation process

CC = gcc
CFLAGS = -Wall -Wextra -02 -Iinclude
SRC = src/parser.c
OUT = build/parser

# default target: compile the parser

all:
	mkdir -p build
	$(CC) $(CFLAGS) $(SRC) -o $(OUT)

# removed compiled artifacts
clean:
	rm -rf build

# compile and run with sample log
run: 
	./build/parser ../logs/sample.log
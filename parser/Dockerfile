FROM gcc:latest

WORKDIR /app

# copy source code
COPY src/parser.c ./src/

# compile the parser
RUN mkdir -p build && \
    gcc -Wall -Wextra -O2 src/parser.c -o build/parser

CMD ["./build/parser"]
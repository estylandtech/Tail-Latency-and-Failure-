# Build the TLS handshake benchmark client and server against a specific OpenSSL.
# Usage: make OPENSSL=/opt/openssl-3.5.10
OPENSSL ?= /opt/openssl-3.5.10
CC      ?= gcc
CFLAGS  ?= -O2 -Wall -Wextra -D_GNU_SOURCE -I$(OPENSSL)/include
LDFLAGS ?= -L$(OPENSSL)/lib -Wl,-rpath,$(OPENSSL)/lib
LIBS    := -lssl -lcrypto

all: bin/pqc_client bin/pqc_server
bin/%: src/%.c
	@mkdir -p bin
	$(CC) $(CFLAGS) -o $@ $< $(LDFLAGS) $(LIBS)
clean:
	rm -rf bin

/* pqc_server: minimal TLS 1.3 server for handshake benchmarking.
 * Forks one child per connection so that a stalled handshake (e.g. lost packets) never blocks the
 * next one. Tickets and session caching are disabled so that every handshake is a full 1-RTT one.
 * The child completes the handshake (with a deadline) and closes. */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include <openssl/err.h>
#include <openssl/ssl.h>

static double now_ms(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}

static void serve(SSL_CTX *ctx, int fd, double timeout_ms, int verbose) {
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    int one = 1; setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    SSL *ssl = SSL_new(ctx); SSL_set_fd(ssl, fd);
    double deadline = now_ms() + timeout_ms;
    for (;;) {
        int r = SSL_accept(ssl);
        if (r == 1) { if (verbose) fprintf(stderr, "ok %s\n", SSL_get0_group_name(ssl)); break; }
        int e = SSL_get_error(ssl, r);
        if (e != SSL_ERROR_WANT_READ && e != SSL_ERROR_WANT_WRITE) { if (verbose) fprintf(stderr, "fail %d\n", e); break; }
        double rem = deadline - now_ms();
        if (rem <= 0) { if (verbose) fprintf(stderr, "timeout\n"); break; }
        struct pollfd p = {fd, e == SSL_ERROR_WANT_READ ? POLLIN : POLLOUT, 0};
        poll(&p, 1, (int)(rem + 0.999));
    }
    SSL_free(ssl);
    close(fd);
}

int main(int argc, char **argv) {
    const char *group = "X25519:MLKEM512:MLKEM768:MLKEM1024:X25519MLKEM768:SecP256r1MLKEM768:SecP384r1MLKEM1024", *cert = NULL, *key = NULL, *bind_addr = "0.0.0.0";
    int port = 4433, verbose = 0; double timeout_ms = 30000;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        if (!strcmp(a, "--group") && i + 1 < argc) group = argv[++i];
        else if (!strcmp(a, "--cert") && i + 1 < argc) cert = argv[++i];
        else if (!strcmp(a, "--key") && i + 1 < argc) key = argv[++i];
        else if (!strcmp(a, "--port") && i + 1 < argc) port = atoi(argv[++i]);
        else if (!strcmp(a, "--bind") && i + 1 < argc) bind_addr = argv[++i];
        else if (!strcmp(a, "--timeout-ms") && i + 1 < argc) timeout_ms = atof(argv[++i]);
        else if (!strcmp(a, "-v")) verbose = 1;
        else { fprintf(stderr, "unknown argument %s\n", a); return 2; }
    }
    if (!cert || !key) { fprintf(stderr, "--cert and --key are required\n"); return 2; }
    SSL_CTX *ctx = SSL_CTX_new(TLS_server_method());
    SSL_CTX_set_min_proto_version(ctx, TLS1_3_VERSION);
    SSL_CTX_set_max_proto_version(ctx, TLS1_3_VERSION);
    /* The server accepts every group the client may offer; the client restricts its own list. */
    if (!SSL_CTX_set1_groups_list(ctx, group)) { fprintf(stderr, "group not supported: %s\n", group); return 2; }
    SSL_CTX_set_options(ctx, SSL_OP_NO_TICKET);
    SSL_CTX_set_num_tickets(ctx, 0);
    SSL_CTX_set_session_cache_mode(ctx, SSL_SESS_CACHE_OFF);
    if (SSL_CTX_use_certificate_chain_file(ctx, cert) != 1 || SSL_CTX_use_PrivateKey_file(ctx, key, SSL_FILETYPE_PEM) != 1) {
        ERR_print_errors_fp(stderr); return 2;
    }
    signal(SIGCHLD, SIG_IGN); signal(SIGPIPE, SIG_IGN);
    int ls = socket(AF_INET, SOCK_STREAM, 0), one = 1;
    setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in sa = {.sin_family = AF_INET, .sin_port = htons(port)};
    inet_pton(AF_INET, bind_addr, &sa.sin_addr);
    if (bind(ls, (struct sockaddr *)&sa, sizeof sa) || listen(ls, 1024)) { perror("bind/listen"); return 2; }
    fprintf(stderr, "pqc_server listening on %s:%d, groups=%s, %s\n", bind_addr, port, group, OpenSSL_version(OPENSSL_VERSION));
    for (;;) {
        int fd = accept(ls, NULL, NULL);
        if (fd < 0) { if (errno == EINTR) continue; perror("accept"); continue; }
        pid_t p = fork();
        if (p == 0) { close(ls); serve(ctx, fd, timeout_ms, verbose); _exit(0); }
        close(fd);
    }
}

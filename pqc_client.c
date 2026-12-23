/* pqc_client: times full TLS 1.3 handshakes (fresh TCP connection each trial, no resumption).
 *
 * One CSV row per trial. Handshake time (total_ms) runs from the start of connect() to the
 * return of SSL_connect(); it is split into tcp_ms and tls_ms. Failures are recorded with a
 * cause, never dropped. The negotiated group is read back and compared with the requested one.
 * Extra per-trial measurements: thread CPU time, bytes on the socket BIOs, ClientHello and
 * ServerHello message sizes, TCP retransmissions and the sending MSS (TCP_INFO).
 */
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#include <openssl/err.h>
#include <openssl/ssl.h>

struct trial {
    size_t ch_len, sh_len;
};

static double now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}
static double thread_cpu_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts);
    return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}

static void msg_cb(int write_p, int version, int content_type, const void *buf, size_t len,
                   SSL *ssl, void *arg) {
    (void)version; (void)ssl;
    struct trial *t = arg;
    if (content_type != SSL3_RT_HANDSHAKE || len < 1) return;
    unsigned char ht = ((const unsigned char *)buf)[0];
    if (write_p && ht == 1) t->ch_len = len;   /* ClientHello (handshake message incl. 4-byte header) */
    if (!write_p && ht == 2) t->sh_len = len;  /* ServerHello */
}

/* wait for fd event until absolute deadline (ms, monotonic). returns 1 ready, 0 timeout, -1 error */
static int wait_fd(int fd, short ev, double deadline) {
    for (;;) {
        double rem = deadline - now_ms();
        if (rem <= 0) return 0;
        struct pollfd p = {.fd = fd, .events = ev};
        int r = poll(&p, 1, (int)(rem + 0.999));
        if (r > 0) return 1;
        if (r == 0) return 0;
        if (errno != EINTR) return -1;
    }
}

static const char *errno_class(int e) {
    switch (e) {
    case ECONNREFUSED: return "conn_refused";
    case ECONNRESET: case EPIPE: return "conn_reset";
    case ETIMEDOUT: return "tcp_timeout";
    case EHOSTUNREACH: case ENETUNREACH: return "unreachable";
    default: return "sock_error";
    }
}

struct result {
    int success;
    char err[48];
    double total_ms, tcp_ms, tls_ms, cpu_ms;
    unsigned long bytes_out, bytes_in;
    unsigned retrans, mss;
    char group_neg[48];
    struct trial t;
};

static void fill_tcp_info(int fd, struct result *r) {
    struct tcp_info ti;
    socklen_t l = sizeof ti;
    memset(&ti, 0, sizeof ti);
    if (getsockopt(fd, IPPROTO_TCP, TCP_INFO, &ti, &l) == 0) {
        r->retrans = ti.tcpi_total_retrans;
        r->mss = ti.tcpi_snd_mss;
    }
}

static void one_trial(SSL_CTX *ctx, const struct sockaddr_storage *ss, socklen_t sl, const char *sni,
                      double timeout_ms, int mss, struct result *r) {
    memset(r, 0, sizeof *r);
    strcpy(r->err, "ok");
    strcpy(r->group_neg, "");
    double cpu0 = thread_cpu_ms();
    double t0 = now_ms(), deadline = t0 + timeout_ms;
    int fd = socket(ss->ss_family, SOCK_STREAM, 0);
    if (fd < 0) { strcpy(r->err, "sock_error"); return; }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    if (mss > 0) setsockopt(fd, IPPROTO_TCP, TCP_MAXSEG, &mss, sizeof mss);

    int rc = connect(fd, (const struct sockaddr *)ss, sl);
    if (rc < 0 && errno != EINPROGRESS) { strcpy(r->err, errno_class(errno)); goto done; }
    if (rc < 0) {
        int w = wait_fd(fd, POLLOUT, deadline);
        if (w == 0) { strcpy(r->err, "timeout_connect"); goto done; }
        int se = 0; socklen_t sel = sizeof se;
        getsockopt(fd, SOL_SOCKET, SO_ERROR, &se, &sel);
        if (w < 0 || se) { strcpy(r->err, errno_class(se ? se : errno)); goto done; }
    }
    double t_tcp = now_ms();

    SSL *ssl = SSL_new(ctx);
    SSL_set_fd(ssl, fd);
    SSL_set_tlsext_host_name(ssl, sni);
    SSL_set1_host(ssl, sni);
    SSL_set_msg_callback(ssl, msg_cb);
    SSL_set_msg_callback_arg(ssl, &r->t);
    for (;;) {
        ERR_clear_error();
        int c = SSL_connect(ssl);
        if (c == 1) break;
        int e = SSL_get_error(ssl, c);
        if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) {
            int w = wait_fd(fd, e == SSL_ERROR_WANT_READ ? POLLIN : POLLOUT, deadline);
            if (w == 0) { strcpy(r->err, "timeout_tls"); break; }
            if (w < 0) { strcpy(r->err, "sock_error"); break; }
            continue;
        }
        if (e == SSL_ERROR_ZERO_RETURN) strcpy(r->err, "peer_closed");
        else if (e == SSL_ERROR_SYSCALL) strcpy(r->err, errno ? errno_class(errno) : "peer_closed");
        else {
            unsigned long ec = ERR_peek_last_error();
            long vr = SSL_get_verify_result(ssl);
            if (vr != X509_V_OK) snprintf(r->err, sizeof r->err, "cert_verify_%ld", vr);
            else snprintf(r->err, sizeof r->err, "tls_error_%d", ERR_GET_REASON(ec));
        }
        break;
    }
    double t1 = now_ms();
    r->total_ms = t1 - t0; r->tcp_ms = t_tcp - t0; r->tls_ms = t1 - t_tcp;
    r->cpu_ms = thread_cpu_ms() - cpu0;
    BIO *rb = SSL_get_rbio(ssl), *wb = SSL_get_wbio(ssl);
    if (rb) r->bytes_in = (unsigned long)BIO_number_read(rb);
    if (wb) r->bytes_out = (unsigned long)BIO_number_written(wb);
    fill_tcp_info(fd, r);
    if (strcmp(r->err, "ok") == 0) {
        r->success = 1;
        const char *g = SSL_get0_group_name(ssl);
        snprintf(r->group_neg, sizeof r->group_neg, "%s", g ? g : "?");
    }
    SSL_free(ssl);
    close(fd);
    return;
done:
    r->total_ms = now_ms() - t0;
    r->tcp_ms = r->total_ms;
    r->cpu_ms = thread_cpu_ms() - cpu0;
    fill_tcp_info(fd, r);
    close(fd);
}

int main(int argc, char **argv) {
    const char *host = "127.0.0.1", *port = "4433", *group = "X25519", *ca = NULL, *out = NULL,
               *label = "", *sni = "pqc.test";
    int n = 100, warmup = 0, mss = 0, pace_ms = 20, block_id = 0;
    double timeout_ms = 10000;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
#define ARG(name) (!strcmp(a, name) && i + 1 < argc ? argv[++i] : NULL)
        const char *v;
        if ((v = ARG("--host"))) host = v;
        else if ((v = ARG("--port"))) port = v;
        else if ((v = ARG("--group"))) group = v;
        else if ((v = ARG("--ca"))) ca = v;
        else if ((v = ARG("--out"))) out = v;
        else if ((v = ARG("--label"))) label = v;
        else if ((v = ARG("--sni"))) sni = v;
        else if ((v = ARG("--n"))) n = atoi(v);
        else if ((v = ARG("--warmup"))) warmup = atoi(v);
        else if ((v = ARG("--mss"))) mss = atoi(v);
        else if ((v = ARG("--pace-ms"))) pace_ms = atoi(v);
        else if ((v = ARG("--timeout-ms"))) timeout_ms = atof(v);
        else if ((v = ARG("--block-id"))) block_id = atoi(v);
        else { fprintf(stderr, "unknown or incomplete argument: %s\n", a); return 2; }
    }
    if (!ca) { fprintf(stderr, "--ca is required (trust anchor PEM)\n"); return 2; }

    struct addrinfo hints = {.ai_socktype = SOCK_STREAM}, *ai;
    if (getaddrinfo(host, port, &hints, &ai)) { fprintf(stderr, "cannot resolve %s:%s\n", host, port); return 2; }
    struct sockaddr_storage ss; socklen_t sl = ai->ai_addrlen; memcpy(&ss, ai->ai_addr, sl);
    freeaddrinfo(ai);

    SSL_CTX *ctx = SSL_CTX_new(TLS_client_method());
    SSL_CTX_set_min_proto_version(ctx, TLS1_3_VERSION);
    SSL_CTX_set_max_proto_version(ctx, TLS1_3_VERSION);
    if (!SSL_CTX_set1_groups_list(ctx, group)) { fprintf(stderr, "group not supported by this build: %s\n", group); return 2; }
    SSL_CTX_set_options(ctx, SSL_OP_NO_TICKET);
    SSL_CTX_set_session_cache_mode(ctx, SSL_SESS_CACHE_OFF);
    if (!SSL_CTX_load_verify_locations(ctx, ca, NULL)) { fprintf(stderr, "cannot load CA %s\n", ca); return 2; }
    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);

    FILE *f = out ? fopen(out, "a+") : stdout;
    if (!f) { perror("open out"); return 2; }
    if (out) fseek(f, 0, SEEK_END);  /* "a+" reports offset 0 until the first write */
    if (out && ftell(f) == 0)
        fprintf(f, "ts_unix,block_id,label,trial,is_warmup,group_req,group_neg,success,error,total_ms,tcp_ms,"
                   "tls_ms,cpu_ms,bytes_out,bytes_in,ch_len,sh_len,retrans,snd_mss,mss_set\n");
    else if (!out)
        fprintf(f, "ts_unix,block_id,label,trial,is_warmup,group_req,group_neg,success,error,total_ms,tcp_ms,"
                   "tls_ms,cpu_ms,bytes_out,bytes_in,ch_len,sh_len,retrans,snd_mss,mss_set\n");

    int bad_group = 0;
    for (int i = 0; i < n; i++) {
        struct result r;
        one_trial(ctx, &ss, sl, sni, timeout_ms, mss, &r);
        if (r.success && strcasecmp(r.group_neg, group) != 0) { bad_group++; strcpy(r.err, "group_mismatch"); r.success = 0; }
        struct timespec ts; clock_gettime(CLOCK_REALTIME, &ts);
        fprintf(f, "%.3f,%d,%s,%d,%d,%s,%s,%d,%s,%.3f,%.3f,%.3f,%.3f,%lu,%lu,%zu,%zu,%u,%u,%d\n",
                ts.tv_sec + ts.tv_nsec / 1e9, block_id, label, i, i < warmup, group, r.group_neg, r.success,
                r.err, r.total_ms, r.tcp_ms, r.tls_ms, r.cpu_ms, r.bytes_out, r.bytes_in, r.t.ch_len,
                r.t.sh_len, r.retrans, r.mss, mss);
        fflush(f);
        if (pace_ms > 0) usleep(pace_ms * 1000);
    }
    struct rusage ru; getrusage(RUSAGE_SELF, &ru);
    fprintf(stderr, "SUMMARY maxrss_kb=%ld user_s=%.3f sys_s=%.3f group_mismatch=%d openssl=%s\n", ru.ru_maxrss,
            ru.ru_utime.tv_sec + ru.ru_utime.tv_usec / 1e6, ru.ru_stime.tv_sec + ru.ru_stime.tv_usec / 1e6,
            bad_group, OpenSSL_version(OPENSSL_VERSION));
    if (out) fclose(f);
    SSL_CTX_free(ctx);
    return 0;
}

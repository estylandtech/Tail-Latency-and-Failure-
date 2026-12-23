#define _GNU_SOURCE
/* uemu: user-space link emulator for hosts whose kernel has no netem.
 * Joins two TUN devices and applies, independently in each direction, loss, a rate limit and a fixed delay.
 * It reads the argument string that profiles.netem_args() writes for `tc ... netem`, so one campaign file serves both:
 *   limit N | delay Xms | loss random P% | loss gemodel p% r% (1-h)% (1-k)% | loss getime p% Bms (1-h)% (1-k)% | rate Rkbit
 * gemodel: the chain advances once per packet, as in netem (transition first, then the loss draw).
 * getime : continuous-time chain, stationary bad-state share p, mean bad-state duration B ms (not in netem).
 * Order per packet: loss, queue limit, serialisation at the rate, then delay. FIFO, so no reordering.
 * usage: uemu tunA tunB control_file stats_file seed     (SIGHUP: reload control file, append counters to stats_file)
 */
#include <errno.h>
#include <fcntl.h>
#include <linux/if.h>
#include <linux/if_tun.h>
#include <math.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <time.h>
#include <unistd.h>
#define QMAX 4096
struct pkt { double due; int len; unsigned char d[1600]; };
struct dir {
    struct pkt *q; int head, n; double tx_free; int bad; double t_state;
    unsigned long in, lost, over, out, runs; int run; double late_sum, late_max; unsigned long late1;
};
static struct { int limit; double delay, rate; int kind; double p, r, lB, lG, B; } C;
static struct dir D[2]; static volatile sig_atomic_t hup = 0, term = 0; static uint64_t S[2];
static char label[512] = "init";
static uint64_t nx(void) { uint64_t a = S[0], b = S[1]; S[0] = b; a ^= a << 23; S[1] = a ^ b ^ (a >> 17) ^ (b >> 26); return S[1] + b; }
static double U(void) { return (nx() >> 11) * (1.0 / 9007199254740992.0); }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
static void onhup(int s) { (void)s; hup = 1; }
static void onterm(int s) { (void)s; term = 1; }
static int tun(const char *name) {
    int fd = open("/dev/net/tun", O_RDWR | O_NONBLOCK); struct ifreq r; memset(&r, 0, sizeof r);
    r.ifr_flags = IFF_TUN | IFF_NO_PI; strncpy(r.ifr_name, name, IFNAMSIZ - 1);
    if (fd < 0 || ioctl(fd, TUNSETIFF, &r) < 0) { perror("tun"); exit(1); } return fd;
}
static double share(void) { return C.kind == 2 ? C.p / (C.p + C.r) : C.kind == 3 ? C.p : 0; }
static void load(const char *f) {
    char b[512] = ""; FILE *h = fopen(f, "r"); if (h) { if (!fgets(b, sizeof b, h)) b[0] = 0; fclose(h); }
    b[strcspn(b, "\n")] = 0; strcpy(label, b); memset(&C, 0, sizeof C); C.limit = 1000;
    char *sv, *t = strtok_r(b, " ", &sv);
#define NX (t = strtok_r(NULL, " ", &sv), t ? atof(t) : 0)
    for (; t; t = strtok_r(NULL, " ", &sv)) {
        if (!strcmp(t, "limit")) C.limit = NX; else if (!strcmp(t, "delay")) C.delay = NX; else if (!strcmp(t, "rate")) C.rate = NX;
        else if (!strcmp(t, "loss")) { t = strtok_r(NULL, " ", &sv);
            if (!strcmp(t, "random")) { C.kind = 1; C.p = NX / 100; }
            else if (!strcmp(t, "gemodel")) { C.kind = 2; C.p = NX / 100; C.r = NX / 100; C.lB = NX / 100; C.lG = NX / 100; }
            else if (!strcmp(t, "getime")) { C.kind = 3; C.p = NX / 100; C.B = NX; C.lB = NX / 100; C.lG = NX / 100; } }
        else { fprintf(stderr, "uemu: unknown token %s\n", t); exit(2); }
    }
    if (C.limit > QMAX) C.limit = QMAX;
    for (int i = 0; i < 2; i++) { struct pkt *q = D[i].q; memset(&D[i], 0, sizeof D[i]); D[i].q = q; D[i].bad = U() < share(); D[i].t_state = now(); }
}
static void stats(const char *f) {
    FILE *h = fopen(f, "a"); if (!h) return;
    for (int i = 0; i < 2; i++) fprintf(h, "%s,%d,%lu,%lu,%lu,%lu,%lu,%.4f,%.3f,%lu\n", label, i, D[i].in, D[i].lost, D[i].over, D[i].out, D[i].runs,
                                        D[i].out ? D[i].late_sum / D[i].out : 0, D[i].late_max, D[i].late1);
    fclose(h);
}
static int drop(struct dir *d, double t) {
    double pl = 0;
    if (C.kind == 1) pl = C.p;
    else if (C.kind == 2) { if (d->bad) { if (U() < C.r) d->bad = 0; } else if (U() < C.p) d->bad = 1; pl = d->bad ? C.lB : C.lG; }
    else if (C.kind == 3) { /* exact transition over the elapsed time */
        double a = 1 / C.B, k = a / (1 - C.p), e = exp(-(t - d->t_state) * k); d->t_state = t;
        double pb = C.p + ((d->bad ? 1 : 0) - C.p) * e; d->bad = U() < pb; pl = d->bad ? C.lB : C.lG; }
    int x = U() < pl; if (x) { if (!d->run) d->runs++; d->run = 1; } else d->run = 0; return x;
}
int main(int c, char **v) {
    if (c < 6) return 2;
    S[0] = 0x9E3779B97F4A7C15ull * (strtoull(v[5], 0, 10) + 1); S[1] = S[0] ^ 0xD1B54A32D192ED03ull; for (int i = 0; i < 50; i++) nx();
    int fd[2] = {tun(v[1]), tun(v[2])}; for (int i = 0; i < 2; i++) D[i].q = malloc(sizeof(struct pkt) * QMAX);
    prctl(PR_SET_TIMERSLACK, 1000UL); struct sigaction sa = {.sa_handler = onhup}; sigaction(SIGHUP, &sa, 0); sa.sa_handler = onterm; sigaction(SIGTERM, &sa, 0);
    load(v[3]);
    while (!term) {
        if (hup) { hup = 0; stats(v[4]); load(v[3]); }
        double t = now(), next = 1e18;
        for (int i = 0; i < 2; i++) {
            struct dir *d = &D[i];
            while (d->n && d->q[d->head].due <= t) {
                struct pkt *p = &d->q[d->head]; if (write(fd[!i], p->d, p->len) < 0 && errno == EAGAIN) break;
                double l = now() - p->due; d->late_sum += l; if (l > d->late_max) d->late_max = l; if (l > 1) d->late1++;
                d->out++; d->head = (d->head + 1) % QMAX; d->n--;
            }
            if (d->n && d->q[d->head].due < next) next = d->q[d->head].due;
        }
        struct pollfd pf[2] = {{fd[0], POLLIN, 0}, {fd[1], POLLIN, 0}}; struct timespec ts, *tp = NULL;
        if (next < 1e17) { double w = next - now(); if (w < 0) w = 0; ts.tv_sec = w / 1e3; ts.tv_nsec = (long)(fmod(w, 1e3) * 1e6); tp = &ts; }
        if (ppoll(pf, 2, tp, NULL) <= 0) continue;
        for (int i = 0; i < 2; i++) if (pf[i].revents & POLLIN) for (;;) {
            struct dir *d = &D[i]; unsigned char b[1600]; int n = read(fd[i], b, sizeof b); if (n <= 0) break;
            if ((b[0] >> 4) != 4) continue; /* IPv4 only: ignore stray IPv6 housekeeping */
            t = now(); d->in++; if (drop(d, t)) { d->lost++; continue; }
            if (d->n >= C.limit) { d->over++; continue; }
            double st = t > d->tx_free ? t : d->tx_free; d->tx_free = st + (C.rate > 0 ? n * 8 / C.rate : 0);
            struct pkt *p = &d->q[(d->head + d->n) % QMAX]; p->due = d->tx_free + C.delay; p->len = n; memcpy(p->d, b, n); d->n++;
        }
    }
    stats(v[4]); return 0;
}

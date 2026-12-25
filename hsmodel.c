/* hsmodel: Monte Carlo evaluation of the handshake recovery model (paper, Section "Model").
 * Loss: uniform, or a two-state chain clocked by packets or by time. Recovery: Linux TCP rules with documented constants, none fitted.
 * usage: hsmodel KIND MEAN X lB lG RTTms RATEkbit CHSEGS SFSEGS CHBYTES SFBYTES PACEms N SEED
 *   KIND: u | p (X = r) | t (X = mean bad period, ms; MEAN fixes the bad share).  Output: one line of statistics; the last two are the repeat rates of the connection and data stages. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint64_t S[2];
static uint64_t nx(void){uint64_t a=S[0],b=S[1];S[0]=b;a^=a<<23;S[1]=a^b^(a>>17)^(b>>26);return S[1]+b;}
static double U(void){return (nx()>>11)*(1.0/9007199254740992.0);}
static int kind; static double mean,p,r,lB,lG,B,pB; static struct{int bad;double t;}C[2];
static unsigned long sent,lostn,first,again;
static int lose(int d,double t){ /* one packet entering the emulator in direction d at time t */
    double l=mean;
    if(kind=='p'){ if(C[d].bad){if(U()<r)C[d].bad=0;}else if(U()<p)C[d].bad=1; l=C[d].bad?lB:lG; }
    else if(kind=='t'){ double dt=t-C[d].t; if(dt<0)dt=0; double e=exp(-dt/(B*(1-pB))); C[d].t=t; C[d].bad=U()<pB+((C[d].bad?1:0)-pB)*e; l=C[d].bad?lB:lG; }
    sent++; int x=U()<l; lostn+=x; return x; }
static double RTT,rate; static double tx(double b){return rate>0?b*8/rate:0;}
/* Deliver a flight of n segments sent at t in direction d; returns the arrival time of the last missing one. any=1 if a loss occurred. */
static double flight(int d,double t,int n,double bytes,double srtt,double limit,int*any){
    int ok[8],i,left=0; for(i=0;i<n;i++){ok[i]=!lose(d,t); left+=!ok[i];}
    double arr=t+tx(bytes)+RTT/2; if(!left) return arr; *any=1;
    double rto=srtt+fmax(2*srtt,200), next, step=rto;
    if(n==1) next=t+fmin(2*srtt+200,rto);
    else if(left==n) next=t+fmin(2*srtt+4,rto);           /* tail-loss probe resends the last segment */
    else if(!ok[n-1]) next=t+srtt+fmin(2*srtt+200,rto);   /* earlier segments acknowledged, last one missing */
    else next=t+srtt*1.25;                               /* hole reported by SACK: RACK with a quarter-RTT reordering window */
    int probe=1;
    while(next<limit){
        for(i=n-1;i>=0;i--) if(!ok[i]){ first++; if(!lose(d,next)){ok[i]=1;left--;arr=next+tx(1500)+RTT/2;} else again++; if(probe&&n>1&&left) break; }
        if(!left) return arr;
        if(probe&&n>1){ probe=0; next+= ok[n-1]?srtt*1.25:step; } else { probe=0; next+=step; step*=2; }
    }
    return 1e18; }
static int cmp(const void*a,const void*b){float x=*(float*)a,y=*(float*)b;return (x>y)-(x<y);}
int main(int c,char**v){
    if(c<15) return 2;
    kind=v[1][0]; mean=atof(v[2]); double X=atof(v[3]); lB=atof(v[4]); lG=atof(v[5]); RTT=atof(v[6]); rate=atof(v[7]); int m=atoi(v[8]),k=atoi(v[9]); double cb=atof(v[10]),sb=atof(v[11]),pace=atof(v[12]); long N=atol(v[13]);
    S[0]=0x9E3779B97F4A7C15ull*(strtoull(v[14],0,10)+1); S[1]=S[0]^0xD1B54A32D192ED03ull; for(int i=0;i<50;i++)nx();
    pB=(mean-lG)/(lB-lG); r=X; p=r*pB/(1-pB); B=X; for(int d=0;d<2;d++){C[d].bad=U()<pB;C[d].t=0;}
    float*T=malloc(N*sizeof*T); double now=0,sum=0; long del=0,fail=0,g1=0,s1=0,s2=0,d1=0,d2=0; double W0=RTT+fmax(2*RTT,200); const double LIM=10000; double base=2*RTT+tx(60+60+cb+52*m+sb+52*k);
    for(long h=0;h<N;h++){
        double t0=now,lim=t0+LIM,est=1e18,t=t0,step=1000,sa=1e18,sstep=1000; int any=0,tries=0,first_syn=1;
        /* connection set-up: SYN at 0,1,2,3,4,5 s then doubling; server repeats SYN-ACK after 1,2,4 s and answers each SYN it sees */
        while(1){ double tn=t<sa?t:sa; if(tn>=lim||tn>=est) break;
            if(t<=sa){ int l=lose(0,t); if(!l){ double at=t+tx(60)+RTT/2; if(!lose(1,at)){double e=at+tx(60)+RTT/2; if(e<est)est=e;} else any=1; if(first_syn){first_syn=0;sa=at+1000;} } else any=1; t+=step; if(++tries>4)step*=2; }
            else { if(!lose(1,sa)){double e=sa+tx(60)+RTT/2; if(e<est)est=e;} sstep*=2; sa+=sstep; } }
        double end=1e18;
        if(est<lim){ lose(0,est); double srtt=RTT+tx(120); double a=flight(0,est,m,cb+52*m,srtt,lim,&any);
            if(a<lim){ lose(1,a); end=flight(1,a,k,sb+52*k,srtt,lim,&any); } }
        { double c=est<lim?est-t0-RTT:1e9; s1+=c>500; s2+=c>1500; if(est<lim){ double q=end-est; d1+=q>RTT+W0*.5; d2+=q>RTT+W0*1.5; } }
        double tt=end-t0; if(tt>=LIM){tt=LIM;fail++;}
        T[h]=tt; sum+=tt; del+= tt>base+RTT/2; g1+=tt>1000; now=t0+tt;
        for(int i=0;i<4;i++)lose(0,now+i*0.2); lose(1,now+RTT/2); now+=pace; (void)any; }
    qsort(T,N,sizeof*T,cmp);
#define Q(x) T[(long)((N-1)*(x))]
    printf("%.5f %.5f %.5f %.2f %.2f %.2f %.2f %.5f %.4f %.5f %.5f\n",(double)del/N,(double)g1/N,(double)fail/N,Q(.5),Q(.95),Q(.99),sum/N-base,(double)lostn/sent,first?(double)again/first:0,s1?(double)s2/s1:0,d1?(double)d2/d1:0);
    return 0; }

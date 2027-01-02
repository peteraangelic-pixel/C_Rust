/* Own research bench (2027-01-02): extends CPython-json scanstring_bench.c ideas.
 * Scanner variants: scalar, sse2_16 (v2 patch), sse2x4 (64B/iter, 4x16B),
 *   avx2_32, hybrid (AVX2 while remaining>=256, then SSE2, then SWAR-ctz tail).
 * Encoder variants (ensure_ascii, UCS1 input, CPython _json.c semantics):
 *   e0_cpython: two scalar passes (size, then write) like ascii_escape_*.
 *   e1_block:   one SSE2 pass counting escape classes (popcount of movemasks),
 *               then run-copy second pass with memcpy between escapes.
 * Every scanner must match scalar; encoders must match byte-for-byte.
 *   cc -O3 -mavx2 -march=x86-64-v3 -o bench2 bench2.c && taskset -c 0 ./bench2
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#if defined(__SSE2__)
#include <emmintrin.h>
#define HAVE_SSE2 1
#endif
#if defined(__AVX2__)
#include <immintrin.h>
#define HAVE_AVX2 1
#endif
typedef long Py_ssize_t;

static double now_s(void){struct timespec ts;clock_gettime(CLOCK_MONOTONIC,&ts);return ts.tv_sec+ts.tv_nsec*1e-9;}

static inline int is_special(unsigned d,int strict){return d=='"'||d=='\\'||(strict&&d<=0x1f);}

__attribute__((noinline)) static Py_ssize_t v0_scalar(const unsigned char*b,Py_ssize_t end,Py_ssize_t len,int strict){
    Py_ssize_t n; for(n=end;n<len;n++){unsigned d=b[n]; if(d=='"'||d=='\\')break; if(d<=0x1f&&strict)return n;} return n;}

#define ONES UINT64_C(0x0101010101010101)
#define HIGH UINT64_C(0x8080808080808080)
static inline uint64_t swar_special(uint64_t w,int strict){
    uint64_t q=w^UINT64_C(0x2222222222222222), s=w^UINT64_C(0x5c5c5c5c5c5c5c5c);
    uint64_t f=((q-ONES)&~q)|((s-ONES)&~s);
    if(strict){uint64_t c=w&UINT64_C(0xe0e0e0e0e0e0e0e0); f|=(c-ONES)&~c;}
    return f;
}
static Py_ssize_t swar_tail(const unsigned char*b,Py_ssize_t n,Py_ssize_t len,int strict){
    while(len-n>=8){uint64_t w;memcpy(&w,b+n,8);uint64_t f=swar_special(w,strict)&HIGH;
        if(f) return n+(__builtin_ctzll(f)>>3); n+=8;}
    while(n<len){unsigned d=b[n]; if(d=='"'||d=='\\')break; if(d<=0x1f&&strict)return n; n++;}
    return n;}

#ifdef HAVE_SSE2
static inline unsigned sse2_mask(const unsigned char*p,int strict){
    __m128i c=_mm_loadu_si128((const __m128i*)p);
    __m128i sp=_mm_or_si128(_mm_cmpeq_epi8(c,_mm_set1_epi8('"')),_mm_cmpeq_epi8(c,_mm_set1_epi8('\\')));
    if(strict){__m128i lo=_mm_subs_epu8(c,_mm_set1_epi8(0x1f)); sp=_mm_or_si128(sp,_mm_cmpeq_epi8(lo,_mm_setzero_si128()));}
    return (unsigned)_mm_movemask_epi8(sp);
}
__attribute__((noinline)) static Py_ssize_t v3_sse2(const unsigned char*b,Py_ssize_t end,Py_ssize_t len,int strict){
    Py_ssize_t n=end;
    while(len-n>=16){unsigned m=sse2_mask(b+n,strict); if(m)return n+__builtin_ctz(m); n+=16;}
    return swar_tail(b,n,len,strict);}
__attribute__((noinline)) static Py_ssize_t v8_sse2x4(const unsigned char*b,Py_ssize_t end,Py_ssize_t len,int strict){
    Py_ssize_t n=end;
    while(len-n>=64){
        unsigned m0=sse2_mask(b+n,strict),m1=sse2_mask(b+n+16,strict),m2=sse2_mask(b+n+32,strict),m3=sse2_mask(b+n+48,strict);
        if(m0)return n+__builtin_ctz(m0);
        if(m1)return n+16+__builtin_ctz(m1);
        if(m2)return n+32+__builtin_ctz(m2);
        if(m3)return n+48+__builtin_ctz(m3);
        n+=64;}
    while(len-n>=16){unsigned m=sse2_mask(b+n,strict); if(m)return n+__builtin_ctz(m); n+=16;}
    return swar_tail(b,n,len,strict);}
#endif
#ifdef HAVE_AVX2
__attribute__((noinline)) static Py_ssize_t v4_avx2(const unsigned char*b,Py_ssize_t end,Py_ssize_t len,int strict){
    Py_ssize_t n=end;
    __m256i q=_mm256_set1_epi8('"'), s=_mm256_set1_epi8('\\'), lo=_mm256_set1_epi8(0x1f), z=_mm256_setzero_si256();
    while(len-n>=32){
        __m256i c=_mm256_loadu_si256((const __m256i*)(b+n));
        __m256i sp=_mm256_or_si256(_mm256_cmpeq_epi8(c,q),_mm256_cmpeq_epi8(c,s));
        if(strict) sp=_mm256_or_si256(sp,_mm256_cmpeq_epi8(_mm256_subs_epu8(c,lo),z));
        unsigned m=(unsigned)_mm256_movemask_epi8(sp);
        if(m){_mm256_zeroupper(); return n+__builtin_ctz(m);}
        n+=32;}
    _mm256_zeroupper();
#ifdef HAVE_SSE2
    while(len-n>=16){unsigned m=sse2_mask(b+n,strict); if(m)return n+__builtin_ctz(m); n+=16;}
#endif
    return swar_tail(b,n,len,strict);}
__attribute__((noinline)) static Py_ssize_t v9_hybrid(const unsigned char*b,Py_ssize_t end,Py_ssize_t len,int strict){
    Py_ssize_t n=end;
    if(len-n>=256){
        __m256i q=_mm256_set1_epi8('"'), s=_mm256_set1_epi8('\\'), lo=_mm256_set1_epi8(0x1f), z=_mm256_setzero_si256();
        while(len-n>=256){
            __m256i c=_mm256_loadu_si256((const __m256i*)(b+n));
            __m256i sp=_mm256_or_si256(_mm256_cmpeq_epi8(c,q),_mm256_cmpeq_epi8(c,s));
            if(strict) sp=_mm256_or_si256(sp,_mm256_cmpeq_epi8(_mm256_subs_epu8(c,lo),z));
            unsigned m=(unsigned)_mm256_movemask_epi8(sp);
            if(m){_mm256_zeroupper(); return n+__builtin_ctz(m);}
            n+=32;}
        _mm256_zeroupper();}
#ifdef HAVE_SSE2
    while(len-n>=16){unsigned m=sse2_mask(b+n,strict); if(m)return n+__builtin_ctz(m); n+=16;}
#endif
    return swar_tail(b,n,len,strict);}
#endif


__attribute__((noinline)) static Py_ssize_t v10_ssefirst_avx2(const unsigned char*b,Py_ssize_t end,Py_ssize_t len,int strict){
    Py_ssize_t n=end;
#ifdef HAVE_SSE2
    if(len-n>=16){unsigned m=sse2_mask(b+n,strict); if(m)return n+__builtin_ctz(m); n+=16;}
#endif
#ifdef HAVE_AVX2
    { __m256i q=_mm256_set1_epi8('"'), sl=_mm256_set1_epi8('\\'), lo=_mm256_set1_epi8(0x1f), z=_mm256_setzero_si256();
    while(len-n>=32){
        __m256i c=_mm256_loadu_si256((const __m256i*)(b+n));
        __m256i sp=_mm256_or_si256(_mm256_cmpeq_epi8(c,q),_mm256_cmpeq_epi8(c,sl));
        if(strict) sp=_mm256_or_si256(sp,_mm256_cmpeq_epi8(_mm256_subs_epu8(c,lo),z));
        unsigned m=(unsigned)_mm256_movemask_epi8(sp);
        if(m){_mm256_zeroupper(); return n+__builtin_ctz(m);}
        n+=32;}
    _mm256_zeroupper(); }
#endif
#ifdef HAVE_SSE2
    while(len-n>=16){unsigned m=sse2_mask(b+n,strict); if(m)return n+__builtin_ctz(m); n+=16;}
#endif
    return swar_tail(b,n,len,strict);}

/* ---------- encoder (ensure_ascii, UCS1) ---------- */
static const char HEXD[]="0123456789abcdef";
#define S_CHAR(c) ((c)>=' '&&(c)<='~'&&(c)!='\\'&&(c)!='"')
static Py_ssize_t esc_len(unsigned c){
    if(S_CHAR(c))return 1;
    switch(c){case '\\':case '"':case '\b':case '\f':case '\n':case '\r':case '\t':return 2;
    default:return 6;}}
static Py_ssize_t esc_write(unsigned c,unsigned char*o,Py_ssize_t p){
    o[p++]='\\';
    switch(c){case '\\':case '"':o[p++]=c;break;case '\b':o[p++]='b';break;case '\f':o[p++]='f';break;
    case '\n':o[p++]='n';break;case '\r':o[p++]='r';break;case '\t':o[p++]='t';break;
    default:o[p++]='u';o[p++]=HEXD[(c>>12)&0xf];o[p++]=HEXD[(c>>8)&0xf];o[p++]=HEXD[(c>>4)&0xf];o[p++]=HEXD[c&0xf];break;}
    return p;}
/* note: esc_write default writes \u + 4 hex; order fixed below by construction */
static Py_ssize_t e0_cpython(const unsigned char*in,size_t n,unsigned char**out){
    size_t sz=2; for(size_t i=0;i<n;i++)sz+=(size_t)esc_len(in[i]);
    unsigned char*o=malloc(sz); size_t p=0; o[p++]='"';
    for(size_t i=0;i<n;i++){unsigned c=in[i]; if(S_CHAR(c))o[p++]=c; else p=esc_write(c,o,p);}
    o[p++]='"'; *out=o; return (Py_ssize_t)p;}
#ifdef HAVE_SSE2
static int enc_special(unsigned c){return !S_CHAR(c);}
static Py_ssize_t e1_block(const unsigned char*in,size_t n,unsigned char**out){
    /* pass 1: vector count of short escapes (+1 extra) and long escapes (+5 extra) */
    size_t extra=0; size_t i=0;
    __m128i q=_mm_set1_epi8('"'), sl=_mm_set1_epi8('\\'), sp20=_mm_set1_epi8(0x20), tld=_mm_set1_epi8(0x7e), z=_mm_setzero_si128();
    __m128i cb=_mm_set1_epi8('\b'),cf=_mm_set1_epi8('\f'),cn=_mm_set1_epi8('\n'),cr=_mm_set1_epi8('\r'),ct=_mm_set1_epi8('\t');
    while(n-i>=16){
        __m128i c=_mm_loadu_si128((const __m128i*)(in+i));
        unsigned mq=(unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(c,q));
        unsigned ms=(unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(c,sl));
        unsigned mn=(unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(c,cb))
                  | (unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(c,cf))
                  | (unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(c,cn))
                  | (unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(c,cr))
                  | (unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(c,ct));
        /* below 0x20: unsigned < 0x20 via subs_epu8(c,0x1f)==0 ; above 0x7e: c-0x7e unsigned !=0 and c>=0x20 handled by subs saturation: (c-0x7e) wraps for <0x7e to large? use cmpgt signed trick: bytes >=0x7f are negative, or ==0x7f */
        unsigned mlo=(unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(_mm_subs_epu8(c,_mm_set1_epi8(0x1f)),z));
        unsigned mhi=(unsigned)_mm_movemask_epi8(_mm_cmpeq_epi8(c,_mm_set1_epi8(0x7f)))
                   | (unsigned)_mm_movemask_epi8(_mm_cmpgt_epi8(_mm_setzero_si128(),c)); /* signed <0 => >=0x80 */
        unsigned mlong=(mlo|mhi) & ~mn;
        extra += (size_t)(__builtin_popcount(mq)+__builtin_popcount(ms)+__builtin_popcount(mn)) + 5*(size_t)__builtin_popcount(mlong);
        i+=16;}
    for(;i<n;i++){unsigned c=in[i]; if(!S_CHAR(c)) extra += (size_t)(esc_len(c)-1);}
    size_t sz=n+2+extra;
    unsigned char*o=malloc(sz); size_t p=0; o[p++]='"';
    /* pass 2: copy runs */
    size_t run=0; i=0;
    while(i<n){
        /* find next special with SSE2 if enough room */
        size_t nxt=n;
        if(n-i>=16){
            /* scalar-assisted: use 16B blocks */
            size_t j=i;
            while(n-j>=16){
                __m128i c=_mm_loadu_si128((const __m128i*)(in+j));
                __m128i sp=_mm_or_si128(_mm_cmpeq_epi8(c,q),_mm_cmpeq_epi8(c,sl));
                sp=_mm_or_si128(sp,_mm_cmpeq_epi8(_mm_subs_epu8(c,_mm_set1_epi8(0x1f)),z));
                sp=_mm_or_si128(sp,_mm_cmpeq_epi8(c,_mm_set1_epi8(0x7f)));
                sp=_mm_or_si128(sp,_mm_cmpgt_epi8(z,c));
                unsigned m=(unsigned)_mm_movemask_epi8(sp);
                if(m){nxt=j+__builtin_ctz(m);break;}
                j+=16;}
            if(nxt==n){ /* tail may contain special */ for(size_t k=j;k<n;k++){if(enc_special(in[k])){nxt=k;break;}} }
        } else { for(size_t k=i;k<n;k++){if(enc_special(in[k])){nxt=k;break;}} }
        if(nxt>i){memcpy(o+p,in+i,nxt-i); p+=nxt-i; i=nxt;}
        if(i<n){p=esc_write(in[i],o,p); i++; run=i;}
    }
    (void)run;
    o[p++]='"'; *out=o; return (Py_ssize_t)p;}
#endif

typedef Py_ssize_t (*scan_fn)(const unsigned char*,Py_ssize_t,Py_ssize_t,int);
typedef Py_ssize_t (*enc_fn)(const unsigned char*,size_t,unsigned char**);

static unsigned char* make_doc(size_t nvalues,size_t vlen,size_t*out_len){
    size_t cap=nvalues*(vlen+128)+64; unsigned char*b=malloc(cap); size_t p=0;
    p+=(size_t)sprintf((char*)b+p,"[");
    for(size_t i=0;i<nvalues;i++){if(i)p+=(size_t)sprintf((char*)b+p,",");
        p+=(size_t)sprintf((char*)b+p,"{\"id\":%zu,\"name\":\"",i);
        memset(b+p,'a',vlen);p+=vlen;
        p+=(size_t)sprintf((char*)b+p,"\",\"region\":\"eu-west-1\",\"unit\":\"ms\"}");}
    p+=(size_t)sprintf((char*)b+p,"]"); *out_len=p; return b;}

static Py_ssize_t* value_starts(const unsigned char*buf,size_t len,size_t*nout){
    Py_ssize_t*idx=malloc(sizeof(Py_ssize_t)*(len+1)); size_t n=0;
    for(size_t i=0;i<len;i++) if(buf[i]=='"'){idx[n++]=(Py_ssize_t)i+1; for(i++;i<len&&buf[i]!='"';i++){} }
    *nout=n; return idx;}

static void bench_scan_bytes(const char*label,unsigned char*buf,size_t len,scan_fn*fns,const char**names,int nf){
    printf("%-22s",label);
    for(int k=0;k<nf;k++){double best=1e9;
        for(int r=0;r<25;r++){double t0=now_s();(void)fns[k](buf,1,(Py_ssize_t)len,1);double dt=now_s()-t0;if(dt<best)best=dt;}
        printf("  %s=%.1fGB/s",names[k],(double)len/best/1e9);}
    printf("\n");}
static void bench_scan_values(const char*label,unsigned char*buf,size_t len,scan_fn*fns,const char**names,int nf){
    size_t nv=0; Py_ssize_t*st=value_starts(buf,len,&nv); printf("%-22s",label);
    for(int k=0;k<nf;k++){double best=1e9;
        for(int r=0;r<40;r++){double t0=now_s();unsigned long acc=0;
            for(size_t v=0;v<nv;v++)acc+=(unsigned long)fns[k](buf,st[v],(Py_ssize_t)len,1);
            double dt=now_s()-t0; if(dt<best)best=dt; if(acc==0xdeadbeef)printf("x");}
        printf("  %s=%.2fns/str",names[k],best*1e9/(double)nv);}
    printf("\n"); free(st);}

static void bench_enc(const char*label,unsigned char*in,size_t n,enc_fn*fns,const char**names,int nf){
    printf("%-26s",label);
    for(int k=0;k<nf;k++){double best=1e9;
        for(int r=0;r<25;r++){double t0=now_s();unsigned char*o=NULL;Py_ssize_t m=fns[k](in,n,&o);double dt=now_s()-t0;free(o);(void)m;if(dt<best)best=dt;}
        printf("  %s=%.2fGB/s",names[k],(double)n/best/1e9);}
    printf("\n");}

int main(void){
    scan_fn sfns[]={v0_scalar,
#ifdef HAVE_SSE2
    v3_sse2, v8_sse2x4,
#endif
#ifdef HAVE_AVX2
    v4_avx2, v9_hybrid, v10_ssefirst_avx2,
#endif
    };
    const char*snames[]={"scalar",
#ifdef HAVE_SSE2
    "sse2_16","sse2x4_64",
#endif
#ifdef HAVE_AVX2
    "avx2_32","hybrid256","sse1st+avx2",
#endif
    };
    int nsf=(int)(sizeof(sfns)/sizeof(sfns[0]));
    printf("=== correctness fuzz (scanner vs scalar) ===\n");
    {unsigned seed=999;int bad=0;
     for(int t=0;t<200000;t++){size_t n=1+(size_t)((seed=seed*1103515245u+12345u)>>16)%160;
       unsigned char*b=malloc(n);
       for(size_t i=0;i<n;i++){seed=seed*1103515245u+12345u;unsigned r=(seed>>16)%100;
         b[i]=r<88?(unsigned char)('a'+r%26):(r<93?'\"':(r<97?'\\':(unsigned char)(r%0x20)));}
       for(int strict=0;strict<2;strict++){Py_ssize_t want=v0_scalar(b,0,(Py_ssize_t)n,strict);
         for(int k=1;k<nsf;k++){Py_ssize_t got=sfns[k](b,0,(Py_ssize_t)n,strict);
           if(got!=want&&bad++<5)printf("MISMATCH %s t=%d len=%zu strict=%d want=%ld got=%ld\n",snames[k],t,n,strict,(long)want,(long)got);}}
       free(b);}
     printf("scanner fuzz: %s (%d mismatches)\n",bad?"FAIL":"ok",bad);}

    printf("=== scanner: single long value 256KiB ===\n");
    size_t len=256*1024; unsigned char*buf=malloc(len+2); memset(buf,'a',len); buf[len]='"';
    bench_scan_bytes("long_ascii",buf,len,sfns,snames,nsf);
    memset(buf,0xc3,len); bench_scan_bytes("long_latin1",buf,len,sfns,snames,nsf);
    /* escape every 1024 */
    memset(buf,'a',len); for(size_t i=1023;i<len;i+=1024)buf[i]='\\';
    bench_scan_bytes("escape_every_1024",buf,len,sfns,snames,nsf);
    memset(buf,'a',len); for(size_t i=63;i<len;i+=64)buf[i]='\\';
    bench_scan_bytes("escape_every_64",buf,len,sfns,snames,nsf);
    free(buf);
    printf("=== scanner: per-value in documents ===\n");
    size_t dl; unsigned char*doc=make_doc(4000,8,&dl); bench_scan_values("short8B_values",doc,dl,sfns,snames,nsf); free(doc);
    doc=make_doc(400,40,&dl); bench_scan_values("medium40B_values",doc,dl,sfns,snames,nsf); free(doc);
    doc=make_doc(40,4000,&dl); bench_scan_values("long4000B_values",doc,dl,sfns,snames,nsf); free(doc);

    printf("=== encoder correctness ===\n");
    {unsigned seed=4242;int bad=0;
     for(int t=0;t<20000;t++){size_t n=(size_t)((seed=seed*1103515245u+12345u)>>16)%200;
       unsigned char*b=malloc(n);
       for(size_t i=0;i<n;i++){seed=seed*1103515245u+12345u;unsigned r=(seed>>16)%100;
         b[i]=r<70?(unsigned char)('a'+r%26):(r<76?'\"':(r<82?'\\':(r<88?(unsigned char)(r%0x20):(unsigned char)(0x80+r%0x80))));}
       unsigned char*o0=NULL,*o1=NULL; Py_ssize_t m0=e0_cpython(b,n,&o0);
#ifdef HAVE_SSE2
       Py_ssize_t m1=e1_block(b,n,&o1);
       if(m0!=m1||memcmp(o0,o1,(size_t)m0)){if(bad++<3){printf("ENC MISMATCH t=%d n=%zu m0=%ld m1=%ld\n",t,n,(long)m0,(long)m1);}}
       free(o1);
#endif
       free(o0);free(b);}
     printf("encoder fuzz: %s (%d mismatches, 20000 buffers)\n",bad?"FAIL":"ok",bad);}

    printf("=== encoder: ensure_ascii UCS1, 256KiB ===\n");
    enc_fn efns[]={e0_cpython
#ifdef HAVE_SSE2
    ,e1_block
#endif
    };
    const char*enames[]={"e0_cpython"
#ifdef HAVE_SSE2
    ,"e1_block"
#endif
    };
    int nef=(int)(sizeof(efns)/sizeof(efns[0]));
    size_t elen=256*1024; unsigned char*eb=malloc(elen);
    memset(eb,'a',elen); bench_enc("pure_ascii",eb,elen,efns,enames,nef);
    for(size_t i=4095;i<elen;i+=4096)eb[i]='\n'; bench_enc("newline_every_4096",eb,elen,efns,enames,nef);
    memset(eb,'a',elen); for(size_t i=63;i<elen;i+=64)eb[i]='\n'; bench_enc("newline_every_64",eb,elen,efns,enames,nef);
    memset(eb,'a',elen); for(size_t i=7;i<elen;i+=8)eb[i]='"'; bench_enc("quote_every_8",eb,elen,efns,enames,nef);
    memset(eb,0xe9,elen); bench_enc("all_latin1_e9",eb,elen,efns,enames,nef);
    /* sentence-like */
    const char*phrase="The quick brown fox jumps over the lazy dog 0123456789. ";
    for(size_t i=0;i<elen;i++)eb[i]=(unsigned char)phrase[i%55];
    bench_enc("sentence_like",eb,elen,efns,enames,nef);
    free(eb);
    return 0;}

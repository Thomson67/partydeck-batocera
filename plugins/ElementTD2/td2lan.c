/*
 * PartyDeck - Element TD 2 x64, serveur LAN de J1 sur le port 8080.
 * Aucune donnée du jeu n'est lue ou fabriquée. Les erreurs normales de Winsock
 * ont priorité. Un résultat asynchrone n'est conservé que sur le même thread.
 *
 * Build with MinGW-w64 from this directory, then update MODULE_HASH in
 * scripts/partydeck_element_td2_host.py if the resulting binary differs.
 * x86_64-w64-mingw32-gcc -Os -shared -nostdlib -fno-builtin -s -Wl,-e,DllMain,--no-insert-timestamp -o td2lan.dll td2lan.c td2lan.def -lws2_32 -lkernel32
 * Local tests on Linux: cc -std=c11 -pthread -O2 check.c -o check && ./check
 */
typedef unsigned int DWORD;
typedef unsigned long long Word;
typedef unsigned char Byte;
typedef Word Socket;
#define PENDING 10035
#define INPROGRESS 10036
#define INVALID_INDEX 0xffffffffu
#define ATTACH 1
#define DETACH 0

#ifdef TD2_TEST
#include "mocks.h"
#else
extern int connect(Socket,const Byte*,int);
extern int getpeername(Socket,Byte*,int*);
extern int WSAGetLastError(void);
extern void WSASetLastError(int);
extern DWORD TlsAlloc(void);
extern int TlsFree(DWORD);
extern int TlsSetValue(DWORD,void*);
extern void *TlsGetValue(DWORD);
extern DWORD GetTickCount(void);
extern void OutputDebugStringA(const char*);
#endif

static DWORD slot = INVALID_INDEX;
static const char *volatile confirmed_message = "TD2LAN_8080_PEER_OK";

int DllMain(void *module, DWORD reason, void *reserved)
{
    (void)module;
    if (reason==ATTACH) slot=TlsAlloc();
    if (reason==DETACH && !reserved && slot!=INVALID_INDEX) TlsFree(slot);
    return 1;
}

/* Identifiants de destination limités à la boucle locale et à l'IP de J1. */
static int host8080(const Byte *a, int n)
{
    if (!a || n<16 || a[1] || a[2]!=0x1f || a[3]!=0x90) return 0;
    int offset=0;
    if (a[0]==23 && n>=28) {
        for (int i=8;i<18;i++) if (a[i]) return 0;
        if (!a[18] && !a[19] && !a[20] && !a[21] && !a[22] && a[23]==1) return 3;
        if (a[18]!=255 || a[19]!=255) return 0;
        offset=4;
        a+=16;
    } else if (a[0]!=2) return 0;
    if (a[4]==127 && !a[5] && !a[6] && a[7]==1) return 1+offset;
    if (a[4]==192 && a[5]==168 && a[6]==247 && a[7]==11) return 2+offset;
    return 0;
}

int td2_connect(Socket s,const Byte *a,int n)
{
    int rc=connect(s,a,n);
    int err=WSAGetLastError();
    if (slot==INVALID_INDEX) return rc;
    TlsSetValue(slot,0);
    if (rc==-1 && (err==0 || err==PENDING || err==INPROGRESS) && host8080(a,n)) {
        int keep=err;
        if (err==0) {
            /* Ne rétablir WSAEWOULDBLOCK qu'après avoir confirmé le pair exact.
             * Aucun changement de résultat si la socket est réellement en échec. */
            Byte peer[32];
            int len=(int)sizeof(peer);
            if (getpeername(s,peer,&len)==0 && host8080(peer,len)==host8080(a,n)) {
                keep=PENDING;
                OutputDebugStringA(confirmed_message);
            } else {
                OutputDebugStringA("TD2LAN_8080_UNCONFIRMED");
            }
        } else {
            OutputDebugStringA("TD2LAN_8080_ASYNC");
        }
        if (keep && !TlsSetValue(slot,(void*)(((Word)GetTickCount()<<16)|(DWORD)keep)))
            OutputDebugStringA("TD2LAN_8080_TLS_ERROR");
    }
    WSASetLastError(err);
    return rc;
}

int td2_error(void)
{
    int actual=WSAGetLastError();
    if (slot==INVALID_INDEX) return actual;
    Word token=(Word)TlsGetValue(slot);
    if (token) {
        TlsSetValue(slot,0);
        if (!actual && (DWORD)(GetTickCount()-(DWORD)(token>>16))<=250u) {
            actual=(int)(token & 0xffffu);
            OutputDebugStringA(actual==PENDING ? "TD2LAN_8080_RETURN_10035" : "TD2LAN_8080_RETURN_10036");
        } else {
            OutputDebugStringA("TD2LAN_8080_PRESERVED");
        }
    }
    WSASetLastError(actual);
    return actual;
}

void td2_set_error(int err)
{
    if (slot!=INVALID_INDEX) TlsSetValue(slot,0);
    WSASetLastError(err);
}

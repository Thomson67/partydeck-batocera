#include <string.h>
#include <assert.h>
#include <stdio.h>
#include <pthread.h>
static _Thread_local int error,orig,rc,match;
static _Thread_local DWORD now;
static _Thread_local const Byte *address;
static _Thread_local void *storage;
static _Thread_local int len;
static _Thread_local int calls;
static int connect(Socket s,const Byte*a,int n){(void)s;address=a; len=n;error=orig;return rc;}
static int getpeername(Socket s,Byte*b,int*n){(void)s;calls++;
 if(!match){error=10057;return -1;}assert(*n>=len);memcpy(b,address,len);*n=len;if(match==2) b[3]++;return 0;}
static int WSAGetLastError(void){return error;}
static void WSASetLastError(int n){error=n;}
static DWORD TlsAlloc(void){return 21;}
static int TlsFree(DWORD i){return i==21;}
static int TlsSetValue(DWORD i,void*p){assert(i==21);storage=p;return 1;}
static void *TlsGetValue(DWORD i){assert(i==21);error=0;return storage;}
static DWORD GetTickCount(void){return now;}
static void OutputDebugStringA(const char*s){(void)s;error=1234;}

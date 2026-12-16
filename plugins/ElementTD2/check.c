#define TD2_TEST 1
#include "td2lan.c"
static Byte host[16]={2,0,31,144,127,0,0,1};
void *other(void *p){(void)p; error=0; assert(td2_error()==0);return NULL;}
int main(void){
 assert(DllMain(NULL,ATTACH,NULL));
 rc=-1;orig=0;match=1;
 assert(td2_connect(1,host,16)==-1 && calls==1);
 pthread_t t;pthread_create(&t,NULL,other,NULL);pthread_join(t,NULL);
 assert(td2_error()==10035);error=0;assert(td2_error()==0);
 match=0;td2_connect(1,host,16);assert(td2_error()==0);
 match=2;td2_connect(1,host,16);assert(td2_error()==0);
 match=1;
 for (int code=10000;code<10100;code++) {
    orig=code;int n=calls;assert(td2_connect(1,host,16)==-1);assert(calls==n);
    assert(td2_error()==code && error==code);
 }
 orig=10035;td2_connect(1,host,16);error=0;assert(td2_error()==10035);
 orig=10036;td2_connect(1,host,16);error=0;assert(td2_error()==10036);
 orig=10035;td2_connect(1,host,16);error=10061;assert(td2_error()==10061);
 orig=10035;td2_connect(1,host,16);td2_set_error(0);assert(td2_error()==0);
 orig=0;td2_connect(1,host,16);now+=251;assert(td2_error()==0);
 now=0xfffffff0;td2_connect(1,host,16);now+=45;assert(td2_error()==10035);
 int n=calls;
 host[3]++;td2_connect(1,host,16);assert(td2_error()==0);host[3]--;
 host[7]=2;td2_connect(1,host,16);assert(td2_error()==0);host[7]=1;
 rc=0;assert(!td2_connect(1,host,16));assert(td2_error()==0&&calls==n);
 rc=-1;Byte j1[16]={2,0,31,144,192,168,247,11};td2_connect(1,j1,16);assert(td2_error()==10035);
 /* Guest connection to J1. Unity can clear the thread's pending status
    before the first WSAGetLastError. Never replace a concrete error. */
 orig=PENDING;
 assert(td2_connect(1,j1,16)==-1);
 error=0;assert(td2_error()==PENDING);
 error=0;assert(td2_error()==0);
 td2_connect(1,j1,16);error=10061;assert(td2_error()==10061);
 j1[3]++;td2_connect(1,j1,16);error=0;assert(td2_error()==0);j1[3]--;
 orig=0;
 j1[7]++;td2_connect(1,j1,16);assert(td2_error()==0);
 Byte v6[28]={23,0,31,144};v6[23]=1;
 td2_connect(1,v6,28);assert(td2_error()==10035);
 v6[18]=v6[19]=255;v6[20]=127;td2_connect(1,v6,28);assert(td2_error()==10035);
 assert(DllMain(NULL,DETACH,NULL));puts("OK : retours Winsock simulés, 100 erreurs, délais, IPv4/IPv6, isolation de thread");
}

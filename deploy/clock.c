// Read-only clock sample, based on rl-stock/scripts/inspect_collection_host.py.
#include <stdio.h>
#include <sys/timex.h>
int main(void) {
#ifdef __APPLE__
    struct ntptimeval t = {0};
    int state = ntp_gettime(&t);
    int ok = state == TIME_OK;
#else
    struct timex t = {0}; // modes=0, query only
    int state = adjtimex(&t);
    int ok = state >= 0 && state != TIME_ERROR && !(t.status & STA_UNSYNC);
#endif
    if (state < 0) return 1;
    printf("{\"state\":%d,\"synchronized\":%s,\"maxerror_us\":%ld,\"esterror_us\":%ld}\n",
           state, ok ? "true" : "false", (long)t.maxerror, (long)t.esterror);
    return 0;
}

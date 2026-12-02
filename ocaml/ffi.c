/* Local C ABI. All arguments/results are copied; every OCaml allocation is
 * rooted. Foreign threads register for the duration of a call. The runtime
 * domain lock serializes callbacks, including calls from ctypes without GIL. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <caml/mlvalues.h>
#include <caml/alloc.h>
#include <caml/memory.h>
#include <caml/callback.h>
#include <caml/threads.h>

static pthread_once_t startup_once = PTHREAD_ONCE_INIT;
static void startup(void) {
    char *argv[] = { "market-genesis-ocaml", NULL };
    caml_startup(argv);
    caml_release_runtime_system();
}
void mg_init(void) { pthread_once(&startup_once, startup); }
static int enter(void) {
    mg_init();
    int registered = caml_c_thread_register();
    caml_acquire_runtime_system();
    return registered;
}
static void leave(int registered) {
    caml_release_runtime_system();
    if (registered) caml_c_thread_unregister();
}
static char *invoke(const char *name, int count, value *args) {
    CAMLparamN(args, count);
    CAMLlocal1(result);
    const value *callback = caml_named_value(name);
    if (!callback) CAMLreturnT(char *, strdup("{\"_error\":\"missing OCaml callback\"}"));
    result = caml_callbackN_exn(*callback, count, args);
    if (Is_exception_result(result))
        CAMLreturnT(char *, strdup("{\"_error\":\"uncaught OCaml exception\"}"));
    size_t length = caml_string_length(result);
    char *copy = malloc(length + 1);
    if (copy) { memcpy(copy, String_val(result), length); copy[length] = '\0'; }
    CAMLreturnT(char *, copy);
}
static int64_t create_locked(void) {
    CAMLparam0(); CAMLlocal1(result);
    result = caml_callback_exn(*caml_named_value("mg.create"), Val_unit);
    int64_t handle = Is_exception_result(result) ? 0 : Long_val(result);
    CAMLreturnT(int64_t, handle);
}
int64_t mg_create(void) {
    int registered = enter(); int64_t handle = create_locked(); leave(registered); return handle;
}
static char *submit_locked(int64_t h, const char *agent, size_t an,
                           const char *side, size_t sn, int64_t p, int64_t q, int64_t t, int market) {
    CAMLparam0(); CAMLlocalN(args, 7);
    args[0] = Val_long(h); args[1] = caml_alloc_initialized_string(an, agent);
    args[2] = caml_alloc_initialized_string(sn, side);
    args[3] = Val_long(p); args[4] = Val_long(q); args[5] = Val_long(t); args[6] = Val_bool(market);
    char *result = invoke("mg.submit", 7, args);
    CAMLreturnT(char *, result);
}
char *mg_submit(int64_t h, const char *agent, size_t an, const char *side, size_t sn,
                int64_t p, int64_t q, int64_t t, int market) {
    if (p < 1 || p > INT32_MAX || q < 1 || q > INT32_MAX || t < 0 || t > INT32_MAX)
        return strdup("{\"_error\":\"invalid order domain\"}");
    int registered = enter();
    char *result = submit_locked(h, agent, an, side, sn, p, q, t, market);
    leave(registered); return result;
}
static char *cancel_locked(int64_t h, const char *id, size_t in,
                           const char *agent, size_t an, const char *reason, size_t rn, int64_t t) {
    CAMLparam0(); CAMLlocalN(args, 5);
    args[0] = Val_long(h); args[1] = caml_alloc_initialized_string(in, id);
    args[2] = caml_alloc_initialized_string(an, agent);
    args[3] = caml_alloc_initialized_string(rn, reason);
    if (t < 0) args[4] = Val_none;
    else { args[4] = caml_alloc_small(1, 0); Field(args[4], 0) = Val_long(t); }
    char *result = invoke("mg.cancel", 5, args);
    CAMLreturnT(char *, result);
}
char *mg_cancel(int64_t h, const char *id, size_t in, const char *agent, size_t an,
                const char *reason, size_t rn, int64_t t) {
    if (t < -1 || t > INT32_MAX) return strdup("{\"_error\":\"invalid cancellation timestamp\"}");
    int registered = enter();
    char *result = cancel_locked(h, id, in, agent, an, reason, rn, t);
    leave(registered); return result;
}
static char *query_locked(int64_t h, int op, int64_t count) {
    CAMLparam0(); CAMLlocalN(args, 3);
    args[0] = Val_long(h); args[1] = Val_int(op); args[2] = Val_long(count);
    char *result = invoke("mg.query", 3, args);
    CAMLreturnT(char *, result);
}
char *mg_query(int64_t h, int op, int64_t count) {
    if (count < 0 || count > INT32_MAX) return strdup("{\"_error\":\"invalid depth\"}");
    int registered = enter(); char *result = query_locked(h, op, count); leave(registered); return result;
}
static void destroy_locked(int64_t h) {
    CAMLparam0(); CAMLlocal1(result);
    result = caml_callback_exn(*caml_named_value("mg.destroy"), Val_long(h));
    CAMLreturn0;
}
void mg_destroy(int64_t h) { int registered = enter(); destroy_locked(h); leave(registered); }
void mg_free(void *result) { free(result); }
int mg_abi_version(void) { return 1; }

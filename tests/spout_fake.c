// A stand-in for SpoutLibrary.dll, for the tests: the same object with its functions at the same places in its table, and
// one sender, "Fake wall". Its picture is 1300 x 4 (RGBA with an alpha of 0): red on the left half, green on the right.
// FAKE_SPOUT names a file: while it is missing the sender is gone.
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#define W 1300
#define H 4
struct obj { void **table; bool known, updated; char name[256]; };
static bool there(void) { const char *f = getenv("FAKE_SPOUT"); return !f || access(f, F_OK) == 0; }
static void wrong(struct obj *o) { (void)o; abort(); }   // any other place in the table
static void setName(struct obj *o, const char *n) { strncpy(o->name, n, 255); }
static void nothing(struct obj *o) { (void)o; }
static bool receive(struct obj *o, unsigned char *px, unsigned fmt, bool inv, unsigned fbo) {
  (void)inv; (void)fbo;
  if (fmt != 0x1908 || !there() || strcmp(o->name, "Fake wall")) { o->known = false; return false; }
  if (!o->known) { o->known = o->updated = true; return true; }
  if (!px) return false;
  for (int i = 0; i < W * H; i++) { bool l = i % W < W / 2; px[i * 4] = l ? 255 : 0; px[i * 4 + 1] = l ? 0 : 255; px[i * 4 + 2] = 0; px[i * 4 + 3] = 0; }
  return true;
}
static bool updated(struct obj *o) { bool u = o->updated; o->updated = false; return u; }
static bool isNew(struct obj *o) { (void)o; return true; }
static unsigned width(struct obj *o) { (void)o; return W; }
static unsigned height(struct obj *o) { (void)o; return H; }
static int count(struct obj *o) { (void)o; return there() ? 1 : 0; }
static bool sender(struct obj *o, int i, char *n, int max) { (void)o; if (i) return false; strncpy(n, "Fake wall", max); return true; }
static bool gl(struct obj *o, void *w) { (void)o; (void)w; return true; }
static void *table[171];
void *GetSpout(void) {
  for (int i = 0; i < 171; i++) table[i] = (void *)wrong;
  table[16] = setName; table[18] = nothing; table[20] = receive; table[21] = updated; table[23] = isNew; table[25] = width; table[26] = height;
  table[58] = count; table[59] = sender; table[92] = gl; table[93] = isNew; table[119] = nothing; table[168] = (void *)free;
  struct obj *o = calloc(1, sizeof *o); o->table = table; return o;
}

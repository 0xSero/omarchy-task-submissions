/* Minimal stand-in for libxml2: enough API for the programs in this task. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { char *text; } xmlDoc;

#ifndef XML_VERSION
#error XML_VERSION must be defined
#endif

const char *xmlParserVersion = XML_VERSION;

void xmlInitParser(void) {}

xmlDoc *xmlReadFile(const char *path, const char *encoding, int options) {
    (void)encoding; (void)options;
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    xmlDoc *doc = calloc(1, sizeof *doc);
    size_t cap = 4096, len = 0;
    doc->text = malloc(cap);
    size_t n;
    while ((n = fread(doc->text + len, 1, cap - len - 1, f)) > 0) {
        len += n;
        if (len + 1 >= cap) doc->text = realloc(doc->text, cap *= 2);
    }
    doc->text[len] = 0;
    fclose(f);
    return doc;
}

/* Returns a newly allocated copy of the first <tag>...</tag> content. */
char *xmlGetTagContent(xmlDoc *doc, const char *tag) {
    char open[256], close[256];
    snprintf(open, sizeof open, "<%s>", tag);
    snprintf(close, sizeof close, "</%s>", tag);
    char *a = doc ? strstr(doc->text, open) : NULL;
    if (!a) return NULL;
    a += strlen(open);
    char *b = strstr(a, close);
    if (!b) return NULL;
    return strndup(a, (size_t)(b - a));
}

void xmlFreeDoc(xmlDoc *doc) {
    if (doc) { free(doc->text); free(doc); }
}

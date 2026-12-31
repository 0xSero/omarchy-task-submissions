/* One glyph, as requested by a browser: a page tag and a weak session hint. */
#include <fontconfig/fontconfig.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void show(FcPattern *p, const char *name) {
    FcValue v;
    FcValueBinding binding;
    for (int i = 0; FcPatternGetWithBinding(p, name, i, &v, &binding) == FcResultMatch; i++) {
        if (i) putchar(',');
        printf("%s:%s", binding == FcValueBindingStrong ? "s" : "w",
               v.type == FcTypeString ? (const char *) v.u.s : "?");
    }
    putchar('\n');
}

int main(int argc, char *argv[]) {
    if (argc != 5) {
        fprintf(stderr, "usage: ./probe FAMILIES PAGE SESSION HEXPOINT (use - to omit a tag)\n");
        return 2;
    }
    FcPattern *p = FcPatternCreate();
    for (char *name = strtok(argv[1], ","); name; name = strtok(NULL, ","))
        if (!FcPatternAddString(p, FC_FAMILY, (FcChar8 *) name)) return 3;
    if (strcmp(argv[2], "-") && !FcPatternAddString(p, FC_LANG, (FcChar8 *) argv[2])) return 4;
    if (strcmp(argv[3], "-")) {
        FcValue weak = {.type = FcTypeString, .u.s = (FcChar8 *) argv[3]};
        if (!FcPatternAddWeak(p, FC_LANG, weak, FcTrue)) return 5;
    }
    FcCharSet *chars = FcCharSetCreate();
    FcCharSetAddChar(chars, strtoul(argv[4], NULL, 16));
    FcPatternAddCharSet(p, FC_CHARSET, chars);
    FcCharSetDestroy(chars);

    if (!FcConfigSubstitute(NULL, p, FcMatchPattern)) return 6;
    show(p, FC_LANG);
    show(p, FC_FAMILY);
    FcDefaultSubstitute(p);
    FcResult result;
    FcPattern *face = FcFontMatch(NULL, p, &result);
    FcChar8 *family;
    if (!face || FcPatternGetString(face, FC_FAMILY, 0, &family) != FcResultMatch) return 7;
    puts((const char *) family);
    FcPatternDestroy(face);
    FcPatternDestroy(p);
    return 0;
}

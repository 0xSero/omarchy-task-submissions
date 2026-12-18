typedef struct xmlDoc xmlDoc;
extern const char *xmlParserVersion;
void xmlInitParser(void);
xmlDoc *xmlReadFile(const char *path, const char *encoding, int options);
char *xmlGetTagContent(xmlDoc *doc, const char *tag);
void xmlFreeDoc(xmlDoc *doc);

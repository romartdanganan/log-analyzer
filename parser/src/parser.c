/**
 * Log parser: reads a log file once, top to bottom, and reports what went wrong in it.
 *
 * For every line it works out the level (ERROR, WARN, ...), counts it, and adds it to the
 * hour it happened in. Errors are also grouped, so "timeout after 31ms" and "timeout after
 * 87ms" are counted as the same problem.
 *
 * Usage: parser [--json] [--top N] [--lines N] <logfile>
 * Exit codes: 0 = done, 1 = the file could not be read, 2 = bad arguments
 */
#define _POSIX_C_SOURCE 200809L

#include <ctype.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>

#define HEADER_TOKENS 8     /* a level has to appear in the first few words of a line */
#define MAX_TEXT 400        /* longest message kept for the report, in bytes */
#define MAX_GROUPS 20000    /* stop adding new groups here, so memory stays bounded */
#define TABLE_SIZE 65536    /* must be a power of two, and bigger than MAX_GROUPS */
#define HOUR_LEN 13         /* length of "2024-01-21 10" */

typedef enum { FATAL, ERROR, WARN, INFO, DEBUG, NO_LEVEL, LEVEL_COUNT } Level;

static const char *LEVEL_NAMES[LEVEL_COUNT] = {"fatal", "error", "warn", "info", "debug", "none"};

static const struct {
    const char *word;
    Level level;
} LEVEL_WORDS[] = {
    {"FATAL", FATAL},   {"CRITICAL", FATAL}, {"CRIT", FATAL},   {"PANIC", FATAL},
    {"ERROR", ERROR},   {"ERR", ERROR},      {"SEVERE", ERROR}, {"WARN", WARN},
    {"WARNING", WARN},  {"INFO", INFO},      {"NOTICE", INFO},  {"DEBUG", DEBUG},
    {"TRACE", DEBUG},
};
#define LEVEL_WORD_COUNT (sizeof(LEVEL_WORDS) / sizeof(LEVEL_WORDS[0]))

/* One entry in a hash table: a piece of text and how often it was seen. */
typedef struct {
    char *key;
    size_t key_len;
    long count;
    long errors;     /* only used for hours */
    long first_line; /* only used for error groups */
    long last_line;
} Entry;

/* Open-addressing hash table. Entries live in one array in the order they were first seen,
 * and slots hold their index + 1, so 0 means empty. */
typedef struct {
    Entry *entries;
    size_t used;
    size_t capacity;
    unsigned int *slots;
} Table;

typedef struct {
    long line;
    Level level;
    char *text;
    size_t len;
} ErrorLine;

typedef struct {
    long total_lines;
    long levels[LEVEL_COUNT];
    long ungrouped; /* errors seen after the table of groups filled up */
    Table groups;
    Table hours;
    ErrorLine *errors;
    long errors_kept;
} Report;

static void *checked(void *memory) {
    if (!memory) {
        fprintf(stderr, "Out of memory\n");
        exit(1);
    }
    return memory;
}

static char *copy_text(const char *text, size_t len) {
    char *copy = checked(malloc(len + 1));
    memcpy(copy, text, len);
    copy[len] = '\0';
    return copy;
}

/* Shorten text to MAX_TEXT without cutting a multi-byte UTF-8 character in half. */
static size_t clip(const char *text, size_t len) {
    if (len <= MAX_TEXT) return len;
    len = MAX_TEXT;
    while (len > 0 && ((unsigned char)text[len] & 0xC0) == 0x80) len--;
    return len;
}

/* ---------- hash table ---------- */

static void table_init(Table *table) {
    memset(table, 0, sizeof(*table));
    table->slots = checked(calloc(TABLE_SIZE, sizeof(*table->slots)));
}

/* Find the entry for a key, adding it if it's new. Returns NULL when the table is full. */
static Entry *table_get(Table *table, const char *key, size_t len) {
    unsigned int hash = 2166136261u; /* FNV-1a */
    for (size_t i = 0; i < len; i++) hash = (hash ^ (unsigned char)key[i]) * 16777619u;

    size_t slot = hash & (TABLE_SIZE - 1);
    while (table->slots[slot]) {
        Entry *entry = &table->entries[table->slots[slot] - 1];
        if (entry->key_len == len && memcmp(entry->key, key, len) == 0) return entry;
        slot = (slot + 1) & (TABLE_SIZE - 1);
    }
    if (table->used >= MAX_GROUPS) return NULL;

    if (table->used == table->capacity) {
        table->capacity = table->capacity ? table->capacity * 2 : 64;
        table->entries = checked(realloc(table->entries, table->capacity * sizeof(Entry)));
    }
    Entry *entry = &table->entries[table->used++];
    memset(entry, 0, sizeof(*entry));
    entry->key = copy_text(key, len);
    entry->key_len = len;
    table->slots[slot] = (unsigned int)table->used;
    return entry;
}

static void table_free(Table *table) {
    for (size_t i = 0; i < table->used; i++) free(table->entries[i].key);
    free(table->entries);
    free(table->slots);
}

/* ---------- reading one line ---------- */

/* Match a whole word against the level names, so "errors" and "information" don't count. */
static Level level_from_word(const char *word, size_t len) {
    for (size_t i = 0; i < LEVEL_WORD_COUNT; i++) {
        if (strlen(LEVEL_WORDS[i].word) == len && strncasecmp(word, LEVEL_WORDS[i].word, len) == 0)
            return LEVEL_WORDS[i].level;
    }
    return NO_LEVEL;
}

static int is_wrapper(char c) { return strchr("[](){}<>|:,;\"'", c) != NULL && c != '\0'; }

/* Read the level that follows a field name, skipping the separators in between. */
static Level level_from_value(const char *text, size_t len, const char *separators, const char **end) {
    size_t pos = 0;
    while (pos < len && text[pos] && strchr(separators, text[pos])) pos++;
    size_t start = pos;
    while (pos < len && isalpha((unsigned char)text[pos])) pos++;
    Level level = level_from_word(text + start, pos - start);
    if (level != NO_LEVEL) *end = text + pos;
    return level;
}

static Level level_from_json(const char *text, size_t len, const char **end) {
    return level_from_value(text, len, ": \"", end);
}

/* Handles level=error, lvl=error and severity="error". */
static Level level_from_field(const char *token, size_t len, const char **end) {
    static const char *FIELDS[] = {"level=", "lvl=", "severity="};
    for (size_t i = 0; i < sizeof(FIELDS) / sizeof(FIELDS[0]); i++) {
        size_t field_len = strlen(FIELDS[i]);
        if (len > field_len && strncasecmp(token, FIELDS[i], field_len) == 0)
            return level_from_value(token + field_len, len - field_len, "\"", end);
    }
    return NO_LEVEL;
}

/* Find a short piece of text in part of a line. Returns NULL if it isn't there. */
static const char *find_text(const char *line, size_t len, const char *wanted) {
    size_t wanted_len = strlen(wanted);
    for (size_t i = 0; i + wanted_len <= len; i++)
        if (line[i] == wanted[0] && memcmp(line + i, wanted, wanted_len) == 0) return line + i;
    return NULL;
}

/* For lines made of named fields, find just the message: "msg":"Disk full" or msg="Disk full".
 * Without this, everything in quotes would be treated as a detail and grouped together. */
static void find_message_field(const char *line, size_t len, const char **message, size_t *message_len) {
    static const char *FIELDS[] = {"\"msg\":", "\"message\":", " msg=", " message="};
    for (size_t i = 0; i < sizeof(FIELDS) / sizeof(FIELDS[0]); i++) {
        const char *found = find_text(line, len, FIELDS[i]);
        if (!found) continue;

        const char *start = found + strlen(FIELDS[i]), *line_end = line + len;
        while (start < line_end && *start == ' ') start++;
        int quoted = start < line_end && *start == '"';
        if (quoted) start++;

        const char *end = start;
        while (end < line_end && *end != (quoted ? '"' : ' ')) {
            if (*end == '\\' && end + 1 < line_end) end++;
            end++;
        }
        *message = start;
        *message_len = (size_t)((end < line_end ? end : line_end) - start);
        return;
    }
}

/**
 * Work out a line's level from its first few words.
 *
 * Capitals (ERROR) are always taken as a level. Lower case is ambiguous, because "error" is
 * also an ordinary word, so it only counts when it is marked like a level ("error:" or
 * "[error]") or comes straight after a timestamp.
 *
 * JSON lines are the exception, since their level can be anywhere in the line.
 *
 * On a match, *message is moved to just after the level.
 */
static Level find_level(const char *line, size_t len, const char **message) {
    size_t pos = 0;
    int only_numbers_so_far = 1;

    if (len > 0 && line[0] == '{') {
        static const char *KEYS[] = {"\"level\"", "\"severity\"", "\"lvl\""};
        for (size_t i = 0; i < sizeof(KEYS) / sizeof(KEYS[0]); i++) {
            const char *key = find_text(line, len, KEYS[i]);
            size_t left = key ? len - (size_t)(key - line) : 0;
            Level level = key ? level_from_json(key + strlen(KEYS[i]), left - strlen(KEYS[i]), message) : NO_LEVEL;
            if (level != NO_LEVEL) return level;
        }
        return NO_LEVEL;
    }

    for (int token = 0; token < HEADER_TOKENS && pos < len; token++) {
        while (pos < len && isspace((unsigned char)line[pos])) pos++;
        size_t start = pos;
        while (pos < len && !isspace((unsigned char)line[pos])) pos++;
        size_t end = pos;
        if (start == end) break;

        const char *field_end = NULL;
        Level level = level_from_field(line + start, end - start, &field_end);
        if (level != NO_LEVEL) {
            *message = field_end;
            return level;
        }

        size_t word_start = start, word_end = end;
        while (word_start < word_end && is_wrapper(line[word_start])) word_start++;
        while (word_end > word_start && is_wrapper(line[word_end - 1])) word_end--;

        level = level_from_word(line + word_start, word_end - word_start);
        if (level != NO_LEVEL) {
            int capitals = 1;
            for (size_t i = word_start; i < word_end; i++)
                if (!isupper((unsigned char)line[i])) capitals = 0;
            int marked = word_end < end;
            if (capitals || marked || (only_numbers_so_far && token > 0)) {
                *message = line + end;
                return level;
            }
        }

        int has_digit = 0;
        for (size_t i = start; i < end; i++)
            if (isdigit((unsigned char)line[i])) has_digit = 1;
        if (!has_digit) only_numbers_so_far = 0;
    }
    return NO_LEVEL;
}

/* Look for "2024-01-21 10" or "2024-01-21T10" near the start of a line. */
static int find_hour(const char *line, size_t len, char *hour) {
    static const char SHAPE[] = "dddd-dd-dd dd";
    for (size_t start = 0; start < 16 && start + HOUR_LEN < len; start++) {
        size_t i = 0;
        for (; i < HOUR_LEN; i++) {
            char c = line[start + i];
            if (SHAPE[i] == 'd' ? !isdigit((unsigned char)c)
                                : SHAPE[i] == ' ' ? (c != ' ' && c != 'T') : c != SHAPE[i])
                break;
        }
        if (i == HOUR_LEN && line[start + i] == ':') {
            memcpy(hour, line + start, HOUR_LEN);
            hour[10] = ' ';
            return 1;
        }
    }
    return 0;
}

/**
 * Turn a message into a pattern, so the same problem groups together whatever its details:
 *   Payment 4417 failed for 'ana'   ->   Payment # failed for '*'
 */
static size_t make_pattern(const char *message, size_t len, char *out) {
    size_t used = 0, i = 0;
    while (i < len && used < MAX_TEXT) {
        char c = message[i];

        if (c == '\'' || c == '"') {
            const char *close = memchr(message + i + 1, c, len - i - 1);
            int starts_word = i == 0 || !isalnum((unsigned char)message[i - 1]); /* skip don't */
            if (close && starts_word && used + 3 <= MAX_TEXT) {
                out[used++] = c;
                out[used++] = '*';
                out[used++] = c;
                i = (size_t)(close - message) + 1;
                continue;
            }
        }

        /* A run of letters and digits: ids such as 7f3a9c1e become #, words stay. */
        if (isalnum((unsigned char)c)) {
            size_t start = i;
            int digits = 0, all_hex = 1;
            while (i < len && isalnum((unsigned char)message[i])) {
                if (isdigit((unsigned char)message[i])) digits++;
                if (!isxdigit((unsigned char)message[i])) all_hex = 0;
                i++;
            }
            if (digits && all_hex && i - start >= 6) {
                out[used++] = '#';
                continue;
            }
            for (size_t j = start; j < i && used < MAX_TEXT; j++) {
                if (!isdigit((unsigned char)message[j])) out[used++] = message[j];
                else if (j == start || !isdigit((unsigned char)message[j - 1])) out[used++] = '#';
            }
            continue;
        }

        out[used++] = c;
        i++;
    }
    return used;
}

/* ---------- reading the whole file ---------- */

static void handle_line(Report *report, const char *line, size_t len, long lines_to_keep) {
    report->total_lines++;

    const char *message = line;
    Level level = find_level(line, len, &message);
    report->levels[level]++;
    int is_error = level == ERROR || level == FATAL;

    char hour[HOUR_LEN];
    if (find_hour(line, len, hour)) {
        Entry *entry = table_get(&report->hours, hour, HOUR_LEN);
        if (entry) {
            entry->count++;
            entry->errors += is_error;
        }
    }
    if (!is_error) return;

    if (report->errors_kept < lines_to_keep) {
        ErrorLine *kept = &report->errors[report->errors_kept++];
        kept->line = report->total_lines;
        kept->level = level;
        kept->len = clip(line, len);
        kept->text = copy_text(line, kept->len);
    }

    size_t message_len = len - (size_t)(message - line);
    find_message_field(line, len, &message, &message_len);
    while (message_len > 0 && (isspace((unsigned char)*message) || strchr(":]-,|\"", *message))) {
        message++;
        message_len--;
    }
    char pattern[MAX_TEXT];
    size_t pattern_len = make_pattern(message, message_len, pattern);
    Entry *group = table_get(&report->groups, pattern, pattern_len);
    if (!group) {
        report->ungrouped++;
        return;
    }
    if (group->count++ == 0) group->first_line = report->total_lines;
    group->last_line = report->total_lines;
}

static int read_log(FILE *file, Report *report, long lines_to_keep) {
    char *line = NULL;
    size_t size = 0;
    ssize_t len;
    while ((len = getline(&line, &size, file)) != -1) {
        while (len > 0 && (line[len - 1] == '\n' || line[len - 1] == '\r')) len--;
        handle_line(report, line, (size_t)len, lines_to_keep);
    }
    int failed = ferror(file);
    free(line);
    return failed ? -1 : 0;
}

/* ---------- output ---------- */

static int most_common_first(const void *a, const void *b) {
    const Entry *x = a, *y = b;
    if (x->count != y->count) return x->count < y->count ? 1 : -1;
    return x->first_line < y->first_line ? -1 : 1;
}

static int earliest_first(const void *a, const void *b) {
    return memcmp(((const Entry *)a)->key, ((const Entry *)b)->key, HOUR_LEN);
}

/* Length of the valid UTF-8 character at text, or 0 if the bytes aren't valid UTF-8. */
static size_t utf8_length(const unsigned char *text, size_t left) {
    size_t len;
    if (text[0] >= 0xC2 && text[0] <= 0xDF) len = 2;
    else if (text[0] >= 0xE0 && text[0] <= 0xEF) len = 3;
    else if (text[0] >= 0xF0 && text[0] <= 0xF4) len = 4;
    else return 0;
    if (len > left) return 0;
    for (size_t i = 1; i < len; i++)
        if ((text[i] & 0xC0) != 0x80) return 0;
    if (text[0] == 0xE0 && text[1] < 0xA0) return 0; /* longer than it needs to be */
    if (text[0] == 0xED && text[1] > 0x9F) return 0; /* half of a surrogate pair */
    if (text[0] == 0xF0 && text[1] < 0x90) return 0;
    if (text[0] == 0xF4 && text[1] > 0x8F) return 0; /* past the last character */
    return len;
}

/* Logs can hold anything, so escape what JSON needs and replace bytes that aren't text. */
static void print_json_string(const char *text, size_t len) {
    const unsigned char *bytes = (const unsigned char *)text;
    putchar('"');
    for (size_t i = 0; i < len;) {
        unsigned char c = bytes[i];
        if (c == '"' || c == '\\') printf("\\%c", c), i++;
        else if (c < 0x20 || c == 0x7F) printf("\\u%04x", c), i++;
        else if (c < 0x80) putchar(c), i++;
        else {
            size_t char_len = utf8_length(bytes + i, len - i);
            if (char_len) fwrite(bytes + i, 1, char_len, stdout), i += char_len;
            else printf("\\ufffd"), i++;
        }
    }
    putchar('"');
}

static void print_json(const Report *report, size_t top) {
    printf("{\"total_lines\":%ld,\"error_count\":%ld,\"levels\":{", report->total_lines,
           report->levels[ERROR] + report->levels[FATAL]);
    for (int i = 0; i < LEVEL_COUNT; i++)
        printf("%s\"%s\":%ld", i ? "," : "", LEVEL_NAMES[i], report->levels[i]);

    printf("},\"group_count\":%zu,\"ungrouped_errors\":%ld,\"groups\":[", report->groups.used,
           report->ungrouped);
    for (size_t i = 0; i < report->groups.used && i < top; i++) {
        const Entry *group = &report->groups.entries[i];
        printf("%s{\"pattern\":", i ? "," : "");
        print_json_string(group->key, clip(group->key, group->key_len));
        printf(",\"count\":%ld,\"first_line\":%ld,\"last_line\":%ld}", group->count,
               group->first_line, group->last_line);
    }

    printf("],\"hours\":[");
    for (size_t i = 0; i < report->hours.used; i++) {
        const Entry *hour = &report->hours.entries[i];
        printf("%s{\"hour\":\"%s:00\",\"lines\":%ld,\"errors\":%ld}", i ? "," : "", hour->key,
               hour->count, hour->errors);
    }

    printf("],\"errors\":[");
    for (long i = 0; i < report->errors_kept; i++) {
        const ErrorLine *error = &report->errors[i];
        printf("%s{\"line\":%ld,\"level\":\"%s\",\"text\":", i ? "," : "", error->line,
               LEVEL_NAMES[error->level]);
        print_json_string(error->text, error->len);
        putchar('}');
    }
    printf("]}\n");
}

static void print_text(const Report *report, size_t top) {
    printf("%ld lines", report->total_lines);
    for (int i = 0; i < LEVEL_COUNT; i++)
        if (report->levels[i]) printf(", %ld %s", report->levels[i], i == NO_LEVEL ? "without a level" : LEVEL_NAMES[i]);
    printf("\n");
    if (!report->groups.used) {
        printf("\nNo errors found.\n");
        return;
    }

    printf("\nMost common errors (%zu kinds)\n", report->groups.used);
    for (size_t i = 0; i < report->groups.used && i < top; i++) {
        const Entry *group = &report->groups.entries[i];
        printf("%7ld x  %s  (first on line %ld)\n", group->count, group->key, group->first_line);
    }

    const Entry *worst = NULL;
    for (size_t i = 0; i < report->hours.used; i++)
        if (!worst || report->hours.entries[i].errors > worst->errors) worst = &report->hours.entries[i];
    if (worst && worst->errors) printf("\nWorst hour: %s:00, with %ld errors\n", worst->key, worst->errors);
}

/* ---------- main ---------- */

static int usage(const char *program) {
    fprintf(stderr,
            "Usage: %s [--json] [--top N] [--lines N] <logfile>\n"
            "  --json     print the report as JSON\n"
            "  --top N    how many kinds of error to list (default 10)\n"
            "  --lines N  how many error lines to include in the JSON (default 100)\n",
            program);
    return 2;
}

static int parse_count(const char *text, long *value) {
    char *end;
    errno = 0;
    *value = strtol(text, &end, 10);
    return errno == 0 && end != text && *end == '\0' && *value >= 0 && *value <= 100000;
}

int main(int argc, char *argv[]) {
    const char *path = NULL;
    long top = 10, lines_to_keep = 100;
    int json = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--json") == 0) json = 1;
        else if (strcmp(argv[i], "--top") == 0 && i + 1 < argc) {
            if (!parse_count(argv[++i], &top)) return usage(argv[0]);
        } else if (strcmp(argv[i], "--lines") == 0 && i + 1 < argc) {
            if (!parse_count(argv[++i], &lines_to_keep)) return usage(argv[0]);
        } else if (strncmp(argv[i], "--", 2) == 0 || path) return usage(argv[0]);
        else path = argv[i];
    }
    if (!path) return usage(argv[0]);

    struct stat info;
    FILE *file = fopen(path, "rb");
    if (!file) {
        perror(path);
        return 1;
    }
    if (fstat(fileno(file), &info) == 0 && S_ISDIR(info.st_mode)) {
        fprintf(stderr, "%s: is a folder, not a log file\n", path);
        fclose(file);
        return 1;
    }

    Report report;
    memset(&report, 0, sizeof(report));
    table_init(&report.groups);
    table_init(&report.hours);
    report.errors = checked(calloc((size_t)lines_to_keep + 1, sizeof(ErrorLine)));

    int status = read_log(file, &report, lines_to_keep);
    fclose(file);
    if (status != 0) fprintf(stderr, "%s: could not finish reading the file\n", path);
    else {
        if (report.groups.used) qsort(report.groups.entries, report.groups.used, sizeof(Entry), most_common_first);
        if (report.hours.used) qsort(report.hours.entries, report.hours.used, sizeof(Entry), earliest_first);
        if (json) print_json(&report, (size_t)top);
        else print_text(&report, (size_t)top);
    }

    for (long i = 0; i < report.errors_kept; i++) free(report.errors[i].text);
    free(report.errors);
    table_free(&report.groups);
    table_free(&report.hours);
    return status == 0 ? 0 : 1;
}

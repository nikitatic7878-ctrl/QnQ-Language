"""C11-хелперы рантайма QnQ 2.2 (docs/v2.1-spec.md §4, docs/v2.2-spec.md §3–§7).

``RUNTIME_C`` — исходный текст C-хелперов. Он подключается в каждый
сгенерированный файл после стандартных заголовков. Все хелперы имеют
внутреннюю линковку (``static``) и префикс ``qnq_``; сообщения — по-русски
(UTF-8). Чтобы неиспользуемые хелперы не давали ``-Wunused-function``,
каждый помечен ``QNQ_UNUSED``.

Особенности 2.1–2.2:

* строковые встроенные (``Chr``, ``Substr``, ``ToText``, ``ReadLine``,
  ``Trim``, ``Replace``, ``ToLower``/``ToUpper``, ``Arg``, ``ReadAll``)
  возвращают ``text`` через собственные статические буферы — результат
  нельзя хранить и переиспользовать после следующего вызова того же
  встроенного (ограничение документировано в README);
* файлы: таблица на 16 одновременно открытых дескрипторов (0..15);
* аргументы командной строки: ``main`` сохраняет argc/argv в статические
  ``qnq_main_argc``/``qnq_main_argv`` (не конфликтуют с ``qnq_argc``/
  ``qnq_argv`` рантайма Perfix);
* ``Exit`` завершает программу с кодом, ``Fail`` — с сообщением в stderr
  и кодом 1.
"""

__all__ = ["RUNTIME_C"]

RUNTIME_C = r"""
#if defined(__GNUC__) || defined(__clang__)
#  define QNQ_UNUSED __attribute__((unused))
#else
#  define QNQ_UNUSED
#endif

#define QNQ_TEXT_SIZE 256
#define QNQ_FILE_COUNT 16

/* ------------------------------------------------------------------ */
/* Диагностика                                                         */
/* ------------------------------------------------------------------ */

/* Фатальная ошибка времени выполнения: сообщение в stderr и exit(1). */
static QNQ_UNUSED void qnq_error(const char *message)
{
    fprintf(stderr, "ошибка: %s\n", message);
    exit(1);
}

/* Fail: единственный способ явно завершить программу с ошибкой из QnQ. */
static QNQ_UNUSED void qnq_fail(const char *message)
{
    qnq_error(message);
}

/* ------------------------------------------------------------------ */
/* Статические буферы строковых встроенных                             */
/* ------------------------------------------------------------------ */

static char qnq_text_chr[QNQ_TEXT_SIZE];
static char qnq_text_substr[QNQ_TEXT_SIZE];
static char qnq_text_readline[QNQ_TEXT_SIZE];
static char qnq_text_totext[QNQ_TEXT_SIZE];

/* ------------------------------------------------------------------ */
/* Строковые встроенные                                                */
/* ------------------------------------------------------------------ */

/* CharCode: код UTF-8-байта строки по индексу; вне диапазона — 0. */
static QNQ_UNUSED int qnq_char_code(const char *text, int index)
{
    size_t len = strlen(text);

    if (index < 0 || (size_t)index >= len) {
        return 0;
    }
    return (int)(unsigned char)text[index];
}

/* Chr: строка из одного байта с кодом 0..255. */
static QNQ_UNUSED const char *qnq_chr(int code)
{
    if (code < 0 || code > 255) {
        qnq_error("Chr: код байта вне диапазона 0..255");
    }
    qnq_text_chr[0] = (char)(unsigned char)code;
    qnq_text_chr[1] = '\0';
    return qnq_text_chr;
}

/* Substr: подстрока; start клампится в [0, len], длина — по остатку. */
static QNQ_UNUSED const char *qnq_substr(const char *text, int start, int length)
{
    int len = (int)strlen(text);
    int count = 0;

    if (start < 0) {
        start = 0;
    }
    if (start > len) {
        start = len;
    }
    if (length < 0) {
        length = 0;
    }
    if (length > len - start) {
        length = len - start;
    }
    count = length;
    if (count > QNQ_TEXT_SIZE - 1) {
        count = QNQ_TEXT_SIZE - 1;
    }
    if (count > 0) {
        memcpy(qnq_text_substr, text + start, (size_t)count);
    }
    qnq_text_substr[count] = '\0';
    return qnq_text_substr;
}

/* IndexOf: позиция первого вхождения sub или -1. */
static QNQ_UNUSED int qnq_index_of(const char *text, const char *sub)
{
    const char *found = strstr(text, sub);

    if (found == NULL) {
        return -1;
    }
    return (int)(found - text);
}

/* ParseInt: разбор целого (пробелы по краям, знак); не число — фатальная ошибка. */
static QNQ_UNUSED int qnq_parse_int(const char *text)
{
    const char *begin = text;
    char *end = NULL;
    long long value = 0;

    while (*begin == ' ' || *begin == '\t' || *begin == '\r' || *begin == '\n') {
        begin++;
    }
    if (*begin == '\0') {
        qnq_error("ParseInt: пустая строка вместо целого числа");
    }
    errno = 0;
    value = strtoll(begin, &end, 10);
    while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n') {
        end++;
    }
    if (end == begin || *end != '\0' || errno == ERANGE
        || value < (long long)INT_MIN || value > (long long)INT_MAX) {
        qnq_error("ParseInt: не удалось разобрать целое число");
    }
    return (int)value;
}

/* ToText: десятичное представление числа. */
static QNQ_UNUSED const char *qnq_to_text(int value)
{
    snprintf(qnq_text_totext, sizeof(qnq_text_totext), "%d", value);
    return qnq_text_totext;
}

/* ------------------------------------------------------------------ */
/* Файлы и стандартный вывод                                           */
/* ------------------------------------------------------------------ */

static FILE *qnq_file_table[QNQ_FILE_COUNT];

/* Проверка дескриптора: неверный/закрытый — фатальная ошибка. */
static QNQ_UNUSED FILE *qnq_file(int fd, const char *operation)
{
    if (fd < 0 || fd >= QNQ_FILE_COUNT || qnq_file_table[fd] == NULL) {
        fprintf(stderr, "ошибка: неверный дескриптор файла %d (%s)\n", fd, operation);
        exit(1);
    }
    return qnq_file_table[fd];
}

/* Свободный слот таблицы файлов; нет места — фатальная ошибка. */
static QNQ_UNUSED int qnq_file_slot(void)
{
    int slot = 0;

    for (slot = 0; slot < QNQ_FILE_COUNT; slot++) {
        if (qnq_file_table[slot] == NULL) {
            return slot;
        }
    }
    qnq_error("слишком много открытых файлов (максимум 16)");
    return -1;
}

/* OpenRead: дескриптор файла для чтения. */
static QNQ_UNUSED int qnq_open_read(const char *path)
{
    FILE *file = NULL;
    int slot = qnq_file_slot();

    file = fopen(path, "rb");
    if (file == NULL) {
        fprintf(stderr, "ошибка: не удалось открыть файл для чтения: \"%s\"\n", path);
        exit(1);
    }
    qnq_file_table[slot] = file;
    return slot;
}

/* OpenWrite: дескриптор файла для записи (перезапись). */
static QNQ_UNUSED int qnq_open_write(const char *path)
{
    FILE *file = NULL;
    int slot = qnq_file_slot();

    file = fopen(path, "wb");
    if (file == NULL) {
        fprintf(stderr, "ошибка: не удалось открыть файл для записи: \"%s\"\n", path);
        exit(1);
    }
    qnq_file_table[slot] = file;
    return slot;
}

/* ReadLine: одна строка файла без \r\n; в конце файла — "". */
static QNQ_UNUSED const char *qnq_read_line(int fd)
{
    FILE *file = qnq_file(fd, "ReadLine");
    size_t len = 0;
    int ch = 0;
    int has_newline = 0;

    qnq_text_readline[0] = '\0';
    if (fgets(qnq_text_readline, QNQ_TEXT_SIZE, file) == NULL) {
        return qnq_text_readline;
    }
    has_newline = (strchr(qnq_text_readline, '\n') != NULL);
    if (!has_newline && !feof(file)) {
        while ((ch = fgetc(file)) != '\n' && ch != EOF) {
        }
        fprintf(stderr, "предупреждение: строка \"ReadLine\" обрезана до %d символов\n",
                QNQ_TEXT_SIZE - 1);
    }
    len = strlen(qnq_text_readline);
    while (len > 0
           && (qnq_text_readline[len - 1] == '\n' || qnq_text_readline[len - 1] == '\r')) {
        qnq_text_readline[--len] = '\0';
    }
    return qnq_text_readline;
}

/* Eof: 1, если достигнут конец файла (с заглядыванием вперёд), иначе 0. */
static QNQ_UNUSED int qnq_eof(int fd)
{
    FILE *file = qnq_file(fd, "Eof");
    int ch = 0;

    if (feof(file)) {
        return 1;
    }
    ch = fgetc(file);
    if (ch == EOF) {
        return 1;
    }
    ungetc(ch, file);
    return 0;
}

/* Write: записать строку без перевода строки. */
static QNQ_UNUSED void qnq_write(int fd, const char *text)
{
    FILE *file = qnq_file(fd, "Write");

    if (fputs(text, file) == EOF) {
        qnq_error("не удалось записать в файл");
    }
}

/* WriteLine: записать строку и \n. */
static QNQ_UNUSED void qnq_write_line(int fd, const char *text)
{
    FILE *file = qnq_file(fd, "WriteLine");

    if (fputs(text, file) == EOF || fputc('\n', file) == EOF) {
        qnq_error("не удалось записать в файл");
    }
}

/* Close: закрыть дескриптор (повторный/неверный — фатальная ошибка). */
static QNQ_UNUSED void qnq_close(int fd)
{
    FILE *file = qnq_file(fd, "Close");

    if (fclose(file) != 0) {
        qnq_error("не удалось закрыть файл");
    }
    qnq_file_table[fd] = NULL;
}

/* WriteOut: stdout без перевода строки. */
static QNQ_UNUSED void qnq_write_out(const char *text)
{
    if (fputs(text, stdout) == EOF) {
        qnq_error("не удалось записать в стандартный вывод");
    }
}

/* WriteOutLine: stdout с переводом строки. */
static QNQ_UNUSED void qnq_write_out_line(const char *text)
{
    if (fputs(text, stdout) == EOF || fputc('\n', stdout) == EOF) {
        qnq_error("не удалось записать в стандартный вывод");
    }
}

/* ------------------------------------------------------------------ */
/* Ввод со стандартного ввода (Ask)                                    */
/* ------------------------------------------------------------------ */

/* Чтение одной строки ввода и разбор её как int (строка вычитывается целиком). */
static QNQ_UNUSED void qnq_read_int(int *value)
{
    char line[QNQ_TEXT_SIZE];
    char *end = NULL;
    long long parsed = 0;

    if (fgets(line, (int)sizeof(line), stdin) == NULL) {
        qnq_error("не удалось прочитать целое число (конец ввода)");
    }
    errno = 0;
    parsed = strtoll(line, &end, 10);
    if (end == line) {
        qnq_error("некорректный ввод: ожидалось целое число");
    }
    if (errno == ERANGE || parsed < (long long)INT_MIN || parsed > (long long)INT_MAX) {
        qnq_error("целое число вне допустимого диапазона");
    }
    while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n') {
        end++;
    }
    if (*end != '\0') {
        qnq_error("некорректный ввод: ожидалось целое число");
    }
    *value = (int)parsed;
}

/* Чтение одной строки ввода и разбор её как double. */
static QNQ_UNUSED void qnq_read_double(double *value)
{
    char line[QNQ_TEXT_SIZE];
    char *end = NULL;
    double parsed = 0.0;

    if (fgets(line, (int)sizeof(line), stdin) == NULL) {
        qnq_error("не удалось прочитать вещественное число (конец ввода)");
    }
    errno = 0;
    parsed = strtod(line, &end);
    if (end == line) {
        qnq_error("некорректный ввод: ожидалось вещественное число");
    }
    if (errno == ERANGE) {
        qnq_error("вещественное число вне допустимого диапазона");
    }
    while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n') {
        end++;
    }
    if (*end != '\0') {
        qnq_error("некорректный ввод: ожидалось вещественное число");
    }
    *value = parsed;
}

/* Чтение строки со stdin целиком (без завершающих \r\n); пустая строка допустима. */
static QNQ_UNUSED void qnq_read_input_line(char *dst, int dst_size)
{
    size_t len = 0;
    int ch = 0;
    int has_newline = 0;

    if (dst_size < 2) {
        qnq_error("некорректный размер строкового буфера");
    }
    if (fgets(dst, dst_size, stdin) == NULL) {
        qnq_error("не удалось прочитать строку (конец ввода)");
    }
    has_newline = (strchr(dst, '\n') != NULL);
    if (!has_newline && !feof(stdin)) {
        /* Строка длиннее буфера: вычитываем остаток, чтобы не ломать следующий ввод. */
        while ((ch = getchar()) != '\n' && ch != EOF) {
        }
        fprintf(stderr, "предупреждение: строка ввода обрезана до %d символов\n", dst_size - 1);
    }
    len = strlen(dst);
    while (len > 0 && (dst[len - 1] == '\n' || dst[len - 1] == '\r')) {
        dst[--len] = '\0';
    }
}

/* ------------------------------------------------------------------ */
/* Строки-буферы, арифметика, индексы                                  */
/* ------------------------------------------------------------------ */

/* Форматирование строки в буфер с предупреждением при обрезке (не падение).
   name — человекочитаемое имя целевой переменной для диагностики. */
static QNQ_UNUSED void qnq_str_fmt(char *dst, int dst_size, const char *name,
                                   const char *fmt, ...)
{
    va_list args;
    int written = 0;

    if (dst_size < 1) {
        qnq_error("некорректный размер строкового буфера");
    }
    va_start(args, fmt);
    written = vsnprintf(dst, (size_t)dst_size, fmt, args);
    va_end(args);
    if (written < 0) {
        qnq_error("ошибка форматирования строки");
    }
    if (written >= dst_size) {
        fprintf(stderr, "предупреждение: строка \"%s\" обрезана до %d символов\n",
                name, dst_size - 1);
    }
}

/* Целочисленное деление с проверкой деления на ноль и переполнения. */
static QNQ_UNUSED int qnq_div_int(int left, int right)
{
    if (right == 0) {
        qnq_error("деление на ноль");
    }
    if (left == INT_MIN && right == -1) {
        qnq_error("переполнение при делении целых чисел");
    }
    return left / right;
}

/* Вещественное деление с проверкой деления на ноль. */
static QNQ_UNUSED double qnq_div_double(double left, double right)
{
    if (right == 0.0) {
        qnq_error("деление на ноль");
    }
    return left / right;
}

/* Остаток от деления целых с проверкой деления на ноль. */
static QNQ_UNUSED int qnq_mod_int(int left, int right)
{
    if (right == 0) {
        qnq_error("остаток от деления на ноль");
    }
    if (left == INT_MIN && right == -1) {
        return 0;
    }
    return left % right;
}

/* Проверка динамического индекса массива; возвращает индекс или завершает процесс. */
static QNQ_UNUSED int qnq_check_index(int index, int size)
{
    if (index < 0 || index >= size) {
        fprintf(stderr, "ошибка: индекс %d за границами массива (размер %d)\n", index, size);
        exit(1);
    }
    return index;
}

/* ------------------------------------------------------------------ */
/* QnQ 2.2: аргументы командной строки                                 */
/* ------------------------------------------------------------------ */

/* argc/argv сохраняются в main до выполнения тела программы (статики,
   чтобы не конфликтовать с qnq_argc/qnq_argv рантайма Perfix). */
static int qnq_main_argc = 0;
static char **qnq_main_argv = NULL;
static char qnq_text_arg[QNQ_TEXT_SIZE];

/* ArgCount: количество аргументов (argc), включая имя программы. */
static QNQ_UNUSED int qnq_arg_count(void)
{
    return qnq_main_argc;
}

/* Arg: N-й аргумент (0-based); вне диапазона — пустая строка. */
static QNQ_UNUSED const char *qnq_arg_text(int index)
{
    qnq_text_arg[0] = '\0';
    if (index < 0 || index >= qnq_main_argc || qnq_main_argv == NULL
        || qnq_main_argv[index] == NULL) {
        return qnq_text_arg;
    }
    snprintf(qnq_text_arg, sizeof(qnq_text_arg), "%s", qnq_main_argv[index]);
    return qnq_text_arg;
}

/* ------------------------------------------------------------------ */
/* QnQ 2.2: строковые встроенные                                       */
/* ------------------------------------------------------------------ */

static char qnq_text_trim[QNQ_TEXT_SIZE];
static char qnq_text_lower[QNQ_TEXT_SIZE];
static char qnq_text_upper[QNQ_TEXT_SIZE];
static char qnq_text_replace[QNQ_TEXT_SIZE];
static char qnq_text_readall[QNQ_TEXT_SIZE];

/* Trim: убрать пробелы/табы/\r\n по краям. */
static QNQ_UNUSED const char *qnq_trim(const char *text)
{
    size_t begin = 0;
    size_t end = strlen(text);
    size_t length = 0;

    while (begin < end
           && (text[begin] == ' ' || text[begin] == '\t'
               || text[begin] == '\r' || text[begin] == '\n')) {
        begin++;
    }
    while (end > begin
           && (text[end - 1] == ' ' || text[end - 1] == '\t'
               || text[end - 1] == '\r' || text[end - 1] == '\n')) {
        end--;
    }
    length = end - begin;
    if (length > QNQ_TEXT_SIZE - 1) {
        length = QNQ_TEXT_SIZE - 1;
    }
    if (length > 0) {
        memcpy(qnq_text_trim, text + begin, length);
    }
    qnq_text_trim[length] = '\0';
    return qnq_text_trim;
}

/* ToLower: ASCII-нижний регистр. */
static QNQ_UNUSED const char *qnq_to_lower(const char *text)
{
    size_t index = 0;
    size_t len = strlen(text);

    if (len > QNQ_TEXT_SIZE - 1) {
        len = QNQ_TEXT_SIZE - 1;
    }
    for (index = 0; index < len; index++) {
        char ch = text[index];
        if (ch >= 'A' && ch <= 'Z') {
            ch = (char)(ch - 'A' + 'a');
        }
        qnq_text_lower[index] = ch;
    }
    qnq_text_lower[len] = '\0';
    return qnq_text_lower;
}

/* ToUpper: ASCII-верхний регистр. */
static QNQ_UNUSED const char *qnq_to_upper(const char *text)
{
    size_t index = 0;
    size_t len = strlen(text);

    if (len > QNQ_TEXT_SIZE - 1) {
        len = QNQ_TEXT_SIZE - 1;
    }
    for (index = 0; index < len; index++) {
        char ch = text[index];
        if (ch >= 'a' && ch <= 'z') {
            ch = (char)(ch - 'a' + 'A');
        }
        qnq_text_upper[index] = ch;
    }
    qnq_text_upper[len] = '\0';
    return qnq_text_upper;
}

/* StartsWith: 1, если text начинается с prefix, иначе 0. */
static QNQ_UNUSED int qnq_starts_with(const char *text, const char *prefix)
{
    size_t prefix_len = strlen(prefix);

    if (strncmp(text, prefix, prefix_len) == 0) {
        return 1;
    }
    return 0;
}

/* EndsWith: 1, если text заканчивается на suffix, иначе 0. */
static QNQ_UNUSED int qnq_ends_with(const char *text, const char *suffix)
{
    size_t text_len = strlen(text);
    size_t suffix_len = strlen(suffix);

    if (suffix_len > text_len) {
        return 0;
    }
    if (strcmp(text + text_len - suffix_len, suffix) == 0) {
        return 1;
    }
    return 0;
}

/* Replace: заменить все вхождения from на to (результат ≤255 байт). */
static QNQ_UNUSED const char *qnq_replace(const char *text, const char *from,
                                          const char *to)
{
    size_t from_len = strlen(from);
    size_t to_len = strlen(to);
    size_t pos = 0;
    size_t out = 0;

    if (from_len == 0) {
        snprintf(qnq_text_replace, sizeof(qnq_text_replace), "%s", text);
        return qnq_text_replace;
    }
    while (text[pos] != '\0' && out < QNQ_TEXT_SIZE - 1) {
        if (strncmp(text + pos, from, from_len) == 0) {
            size_t index = 0;
            for (index = 0; index < to_len && out < QNQ_TEXT_SIZE - 1; index++) {
                qnq_text_replace[out++] = to[index];
            }
            pos += from_len;
        } else {
            qnq_text_replace[out++] = text[pos++];
        }
    }
    qnq_text_replace[out] = '\0';
    return qnq_text_replace;
}

/* ParseDecimal: разбор decimal (пробелы по краям, знак, точка). */
static QNQ_UNUSED double qnq_parse_decimal(const char *text)
{
    const char *begin = text;
    char *end = NULL;
    double value = 0.0;

    while (*begin == ' ' || *begin == '\t' || *begin == '\r' || *begin == '\n') {
        begin++;
    }
    if (*begin == '\0') {
        qnq_error("ParseDecimal: пустая строка вместо числа");
    }
    errno = 0;
    value = strtod(begin, &end);
    while (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n') {
        end++;
    }
    if (end == begin || *end != '\0' || errno == ERANGE) {
        qnq_error("ParseDecimal: не удалось разобрать число");
    }
    return value;
}

/* ------------------------------------------------------------------ */
/* QnQ 2.2: файловые встроенные                                        */
/* ------------------------------------------------------------------ */

/* OpenAppend: дескриптор файла для дозаписи (создаёт файл при отсутствии). */
static QNQ_UNUSED int qnq_open_append(const char *path)
{
    FILE *file = NULL;
    int slot = qnq_file_slot();

    file = fopen(path, "ab");
    if (file == NULL) {
        fprintf(stderr, "ошибка: не удалось открыть файл для дозаписи: \"%s\"\n", path);
        exit(1);
    }
    qnq_file_table[slot] = file;
    return slot;
}

/* Seek: смещение от начала файла; 0 — успех, -1 — ошибка. */
static QNQ_UNUSED int qnq_seek(int fd, int offset)
{
    FILE *file = qnq_file(fd, "Seek");

    if (fseek(file, (long)offset, SEEK_SET) != 0) {
        return -1;
    }
    return 0;
}

/* FileSize: размер файла в байтах или -1 при ошибке. */
static QNQ_UNUSED int qnq_file_size(int fd)
{
    FILE *file = qnq_file(fd, "FileSize");
    long current = 0;
    long size = 0;

    current = ftell(file);
    if (current < 0) {
        return -1;
    }
    if (fseek(file, 0L, SEEK_END) != 0) {
        return -1;
    }
    size = ftell(file);
    if (fseek(file, current, SEEK_SET) != 0) {
        return -1;
    }
    if (size < 0 || size > (long)INT_MAX) {
        return -1;
    }
    return (int)size;
}

/* Exists: 1, если файл или каталог существует, иначе 0. */
static QNQ_UNUSED int qnq_exists(const char *path)
{
    struct stat info;

    if (stat(path, &info) == 0) {
        return 1;
    }
    return 0;
}

/* ReadAll: прочитать весь файл (до 255 байт, как строки QnQ). */
static QNQ_UNUSED const char *qnq_read_all(int fd)
{
    FILE *file = qnq_file(fd, "ReadAll");
    size_t count = 0;

    count = fread(qnq_text_readall, 1, QNQ_TEXT_SIZE - 1, file);
    qnq_text_readall[count] = '\0';
    return qnq_text_readall;
}

/* ------------------------------------------------------------------ */
/* QnQ 2.2: выход                                                      */
/* ------------------------------------------------------------------ */

/* Exit: завершить программу с заданным кодом. */
static QNQ_UNUSED void qnq_exit(int code)
{
    exit(code);
}
"""

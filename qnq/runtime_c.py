"""C11-хелперы рантайма QnQ 1.1 (docs/v1.1-spec.md, §6 и §9).

``RUNTIME_C`` — исходный текст C-хелперов. Он подключается в каждый
сгенерированный файл после стандартных заголовков. Все хелперы имеют
внутреннюю линковку (``static``) и префикс ``qnq_``; сообщения — по-русски
(UTF-8). Если хелпер не используется сгенерированной программой, компилятор
не должен выдавать предупреждение ``-Wunused-function``, поэтому каждый
хелпер помечен ``QNQ_UNUSED``.
"""

__all__ = ["RUNTIME_C"]

RUNTIME_C = r"""
#if defined(__GNUC__) || defined(__clang__)
#  define QNQ_UNUSED __attribute__((unused))
#else
#  define QNQ_UNUSED
#endif

/* Фатальная ошибка времени выполнения: сообщение в stderr и exit(1). */
static QNQ_UNUSED void qnq_error(const char *message)
{
    fprintf(stderr, "ошибка: %s\n", message);
    exit(1);
}

/* Чтение одной строки ввода и разбор её как int (строка вычитывается целиком). */
static QNQ_UNUSED void qnq_read_int(int *value)
{
    char line[256];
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
    char line[256];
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

/* Чтение строки целиком (без завершающих \r\n); пустая строка допустима. */
static QNQ_UNUSED void qnq_read_line(char *dst, int dst_size)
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
"""

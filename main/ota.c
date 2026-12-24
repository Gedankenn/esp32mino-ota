#include <stdio.h>
#include <string.h>
#include "esp_app_desc.h"
#include "esp_image_format.h"
#include "esp_ota_ops.h"
#include "esp_timer.h"
#include "mbedtls/sha256.h"
#include "mino.h"
#include "policy.h"
#include "stream.h"

typedef struct {
    esp_http_client_handle_t req;
    const char *version;
    const char *digest;
    size_t size;
    mbedtls_sha256_context hash;
    const esp_partition_t *slot;
    esp_ota_handle_t handle;
    esp_app_desc_t desc;
    int64_t deadline;
} transfer;

static int receive(void *arg, void *data, size_t len)
{
    transfer *t = arg;
    if (esp_timer_get_time() > t->deadline) return -1;
    int n = esp_http_client_read(t->req, data, len);
    if (n > 0 && mbedtls_sha256_update(&t->hash, data, n)) return -1;
    return n;
}

static bool begin(void *arg, const void *block, size_t len)
{
    transfer *t = arg;
    size_t offset = sizeof(esp_image_header_t) + sizeof(esp_image_segment_header_t);
    if (len < offset + sizeof(t->desc)) return false;
    esp_image_header_t header;
    memcpy(&header, block, sizeof(header));
    memcpy(&t->desc, (const uint8_t *)block + offset, sizeof(t->desc));
    if (header.magic != ESP_IMAGE_HEADER_MAGIC || header.chip_id != ESP_CHIP_ID_ESP32C3 ||
        t->desc.magic_word != ESP_APP_DESC_MAGIC_WORD ||
        !memchr(t->desc.version, 0, sizeof(t->desc.version)) ||
        !memchr(t->desc.project_name, 0, sizeof(t->desc.project_name)) ||
        !mino_candidate(t->desc.project_name, t->desc.version,
                        "1", true) || strcmp(t->desc.version, t->version)) return false;
    return esp_ota_begin(t->slot, OTA_WITH_SEQUENTIAL_WRITES, &t->handle) == ESP_OK;
}

static bool store(void *arg, const void *data, size_t len)
{
    return esp_ota_write(((transfer *)arg)->handle, data, len) == ESP_OK;
}

static void cancel(void *arg)
{
    esp_ota_abort(((transfer *)arg)->handle);
}

static bool finish(void *arg)
{
    transfer *t = arg;
    unsigned char digest[32];
    char hex[65];
    if (mbedtls_sha256_finish(&t->hash, digest)) {
        cancel(t);
        return false;
    }
    for (int i = 0; i < 32; ++i) snprintf(hex + i*2, 3, "%02x", digest[i]);
    if (strcmp(hex, t->digest) || !esp_http_client_is_complete_data_received(t->req)) {
        cancel(t);
        return false;
    }
    if (esp_ota_end(t->handle) != ESP_OK) return false; // includes RSA verification
    // Reject trailing data or a truncated upload completed by stale flash bytes.
    esp_partition_pos_t pos = { .offset = t->slot->address, .size = t->slot->size };
    esp_image_metadata_t meta = {0};
    return esp_image_verify(ESP_IMAGE_VERIFY, &pos, &meta) == ESP_OK &&
           meta.image_len == t->size;
}

static bool select_slot(void *arg)
{
    return esp_ota_set_boot_partition(((transfer *)arg)->slot) == ESP_OK;
}

bool mino_install(uint32_t job, const char *version, unsigned length, const char *digest)
{
    const esp_partition_t *self = esp_ota_get_running_partition();
    const esp_partition_t *slot = esp_partition_find_first(ESP_PARTITION_TYPE_APP,
                                             ESP_PARTITION_SUBTYPE_APP_OTA_0, "ota_0");
    if (!self || self->subtype != ESP_PARTITION_SUBTYPE_APP_FACTORY ||
        !slot || slot->address != 0x170000 || slot->size != 0x260000 || length > slot->size)
        return false;
    // Ensure even a reset during erase or transfer lands in recovery, not in A.
    if (esp_ota_set_boot_partition(self) != ESP_OK) return false;
    char url[100];
    snprintf(url, sizeof(url), MINO_ORIGIN "/v1/image/%lu", (unsigned long)job);
    int64_t total;
    transfer t = { .slot = slot, .version = version, .digest = digest, .size = length,
                   .deadline = esp_timer_get_time() + 180000000 };
    t.req = mino_request(url, NULL, &total);
    if (!t.req) return false;
    static const mino_io io = {receive, begin, store, cancel, finish, select_slot};
    mbedtls_sha256_init(&t.hash);
    bool ok = total == length && !mbedtls_sha256_starts(&t.hash, 0) &&
              mino_stream(&io, &t, length, slot->size);
    mbedtls_sha256_free(&t.hash);
    esp_http_client_cleanup(t.req);
    return ok;
}

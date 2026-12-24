#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include "esp_app_desc.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "esp_sntp.h"
#include "nvs_flash.h"
#include "mino.h"
#include "policy.h"

#if !CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE || !CONFIG_SECURE_SIGNED_ON_UPDATE || !CONFIG_SECURE_SIGNED_APPS_RSA_SCHEME
#error "Rollback and signed OTA are mandatory"
#endif

static EventGroupHandle_t net;
static nvs_handle_t cfg;
static char auth[80], ca[2500], mac_id[13];
static uint32_t attempted;
static bool recovery, trial;
static esp_timer_handle_t deadline;

static void network_event(void *arg, esp_event_base_t base, int32_t event, void *data)
{
    if (base == IP_EVENT && event == IP_EVENT_STA_GOT_IP) xEventGroupSetBits(net, 1);
    if (base == WIFI_EVENT && event == WIFI_EVENT_STA_DISCONNECTED) xEventGroupClearBits(net, 1);
}

static void setting(const char *key, void *dest, size_t size)
{
    ESP_ERROR_CHECK(nvs_get_str(cfg, key, dest, &size));
}

static void network_start(void)
{
    ESP_ERROR_CHECK(nvs_flash_init_partition("mino_cfg"));
    ESP_ERROR_CHECK(nvs_open_from_partition("mino_cfg", "mino", NVS_READWRITE, &cfg));
    esp_err_t err = nvs_get_u32(cfg, "job", &attempted);
    if (err != ESP_ERR_NVS_NOT_FOUND) ESP_ERROR_CHECK(err);
    strcpy(auth, "Bearer ");
    setting("token", auth + 7, sizeof(auth)-7);
    setting("ca", ca, sizeof(ca));
    wifi_config_t wifi = { .sta = { .threshold.authmode = WIFI_AUTH_WPA2_PSK } };
    char ssid[33];
    setting("ssid", ssid, sizeof(ssid));
    memcpy(wifi.sta.ssid, ssid, strlen(ssid));
    setting("psk", wifi.sta.password, sizeof(wifi.sta.password));
    uint8_t mac[6];
    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_STA));
    snprintf(mac_id, sizeof(mac_id), "%02x%02x%02x%02x%02x%02x", MAC2STR(mac));
    net = xEventGroupCreate();
    ESP_ERROR_CHECK(net ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(esp_netif_create_default_wifi_sta() ? ESP_OK : ESP_FAIL);
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, network_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, network_event, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi));
    ESP_ERROR_CHECK(esp_wifi_start());
    // Local TLS must also work without Internet. The CA predates this build.
    struct timeval now = { .tv_sec = MINO_BUILD_TIME };
    if (time(NULL) < now.tv_sec) settimeofday(&now, NULL);
    esp_sntp_setoperatingmode(SNTP_OPMODE_POLL);
    esp_sntp_setservername(0, "pool.ntp.org");
    esp_sntp_init();
}

esp_http_client_handle_t mino_request(const char *url, const char *body, int64_t *size)
{
    esp_http_client_config_t config = {
        .url = url, .cert_pem = ca, .common_name = MINO_HOST,
        .timeout_ms = 10000, .disable_auto_redirect = true,
        .method = body ? HTTP_METHOD_POST : HTTP_METHOD_GET,
    };
    esp_http_client_handle_t h = esp_http_client_init(&config);
    if (!h) return NULL;
    int n = body ? (int)strlen(body) : 0;
    // Static LAN routing: TLS/SNI and HTTP keep the same authority without public DNS.
    if (esp_http_client_set_header(h, "Host", MINO_HOST ":8144") != ESP_OK ||
        esp_http_client_set_header(h, "Authorization", auth) != ESP_OK ||
        esp_http_client_set_header(h, "Accept-Encoding", "identity") != ESP_OK ||
        (body && esp_http_client_set_header(h, "Content-Type", "application/json") != ESP_OK) ||
        esp_http_client_open(h, n) != ESP_OK || (body && esp_http_client_write(h, body, n) != n) ||
        (*size = esp_http_client_fetch_headers(h)) <= 0 || esp_http_client_get_status_code(h) != 200) {
        esp_http_client_cleanup(h);
        return NULL;
    }
    return h;
}

static void rescue(void)
{
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_APP,
                                             ESP_PARTITION_SUBTYPE_APP_FACTORY, "factory");
    ESP_ERROR_CHECK(esp_ota_set_boot_partition(p));
    esp_restart();
}

// A pending trial rolls back at the next boot. For a previously validated A,
// a panic is also recognised by the reset-reason check on the next entry.
static void expired(void *arg) { esp_system_abort("Mino startup deadline"); }

static void stop_deadline(void)
{
    ESP_ERROR_CHECK(esp_timer_stop(deadline));
    ESP_ERROR_CHECK(esp_timer_delete(deadline));
}

static bool report(void)
{
    wifi_ap_record_t ap;
    if (esp_wifi_sta_get_ap_info(&ap) != ESP_OK) return false;
    char data[320], reply[160] = {0};
    const char *mode = recovery ? "recovery" : trial ? "trial" : "app";
    int n = snprintf(data, sizeof(data),
        "{\"mac\":\"%s\",\"mode\":\"%s\",\"version\":%s,\"rssi\":%d,\"heap\":%lu,"
        "\"uptime\":%lu,\"reset\":%d,\"job\":%lu}", mac_id, mode,
        esp_app_get_description()->version, ap.rssi, (unsigned long)esp_get_free_heap_size(),
        (unsigned long)(esp_timer_get_time()/1000000), esp_reset_reason(), (unsigned long)attempted);
    if (n <= 0 || n >= sizeof(data)) return false;
    int64_t size;
    esp_http_client_handle_t h = mino_request(MINO_ORIGIN "/v1/check", data, &size);
    if (!h) return false;
    bool ok = size < sizeof(reply) && esp_http_client_read_response(h, reply, size) == size;
    esp_http_client_cleanup(h);
    if (!ok) return false;
    if (trial) {
        if (strcmp(reply, "0")) return false;
        ESP_ERROR_CHECK(esp_ota_mark_app_valid_cancel_rollback());
        stop_deadline();
        trial = false;
        return report();
    }
    if (!strcmp(reply, "0")) return true;
    unsigned job, length;
    char version[11], digest[65], extra;
    if (sscanf(reply, "%u %10[0-9] %u %64[0-9a-f]%c", &job, version, &length, digest, &extra) != 4 ||
        strlen(digest) != 64 || length < 8192 || length > 0x260000 || length % 4096 ||
        !mino_candidate(MINO_PROJECT, version, esp_app_get_description()->version, recovery)) return false;
    mino_action_t action = mino_action(recovery, attempted, job);
    if (action == ENTER_RECOVERY) rescue();
#ifdef MINO_FACTORY
    if (action == INSTALL_A) {
        // Consume before transfer: even a brownout must not replay a bad job.
        ESP_ERROR_CHECK(nvs_set_u32(cfg, "job", job));
        ESP_ERROR_CHECK(nvs_commit(cfg));
        attempted = job;
        if (mino_install(job, version, length, digest)) esp_restart();
        ESP_LOGE("mino", "Install failed; waiting for a new order");
        return false;
    }
#endif
    return true;
}

void app_main(void)
{
    const esp_partition_t *running = esp_ota_get_running_partition();
    ESP_ERROR_CHECK(running ? ESP_OK : ESP_FAIL);
    recovery = running->subtype == ESP_PARTITION_SUBTYPE_APP_FACTORY;
#ifdef MINO_FACTORY
    ESP_ERROR_CHECK(recovery ? ESP_OK : ESP_FAIL);
    // If IDF fell back from a corrupt selected A, make the rescue sticky.
    if (esp_ota_get_boot_partition() != running) ESP_ERROR_CHECK(esp_ota_set_boot_partition(running));
#else
    if (recovery || running->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_0) abort();
    esp_ota_img_states_t state;
    if (esp_ota_get_state_partition(running, &state) != ESP_OK) rescue();
    trial = state == ESP_OTA_IMG_PENDING_VERIFY;
    esp_reset_reason_t reason = esp_reset_reason();
    if ((!trial && state != ESP_OTA_IMG_VALID) || reason == ESP_RST_PANIC ||
        reason == ESP_RST_INT_WDT || reason == ESP_RST_TASK_WDT || reason == ESP_RST_WDT) rescue();
#endif
    if (!recovery) {
        const esp_timer_create_args_t args = { .callback = expired, .name = "startup" };
        ESP_ERROR_CHECK(esp_timer_create(&args, &deadline));
        ESP_ERROR_CHECK(esp_timer_start_once(deadline, 45000000));
    }
    network_start();
#ifndef MINO_FACTORY
    if (product_start_and_check() != ESP_OK) rescue();
    if (!trial) stop_deadline();
#endif
    unsigned pause = 2;
    for (;;) {
        if (!(xEventGroupGetBits(net) & 1)) {
            esp_wifi_connect();
            xEventGroupWaitBits(net, 1, pdFALSE, pdTRUE, pdMS_TO_TICKS(8000));
        }
        bool ok = (xEventGroupGetBits(net) & 1) && report();
        vTaskDelay(pdMS_TO_TICKS((ok ? 15 : pause) * 1000));
        pause = ok ? 2 : pause >= 30 ? 60 : pause * 2;
    }
}

#pragma once
#include "esp_err.h"
#include <stdbool.h>

#include <stdint.h>
#include "esp_http_client.h"

#define MINO_ORIGIN "https://192.168.5.245:8144"
#define MINO_HOST "ota.stellacorp.com.br"

esp_http_client_handle_t mino_request(const char *url, const char *payload, int64_t *size);
bool mino_install(uint32_t job, const char *version, unsigned length, const char *digest);

// Runs only on A. Start the product tasks and check critical peripherals.
// Return within 45 s. ESP_FAIL on the first boot causes rollback.
esp_err_t product_start_and_check(void);
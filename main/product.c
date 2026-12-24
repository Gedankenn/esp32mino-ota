#include "mino.h"
#include "esp_log.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

esp_err_t product_start_and_check(void)
{
    ESP_LOGI("product", "Base OTA: checking available heap after Wi-Fi startup");
    vTaskDelay(pdMS_TO_TICKS(3000));
    return esp_get_free_heap_size() >= 32768 ? ESP_OK : ESP_ERR_NO_MEM;
}

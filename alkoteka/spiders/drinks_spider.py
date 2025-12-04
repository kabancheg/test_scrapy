import os
import re
import scrapy
import json
from urllib.parse import urlencode


class DrinksSpider(scrapy.Spider):
    name = "drinks"

    catalog_per_page = 30
    target_region_name = "Краснодар"  # ← какой регион выбираем
    regions_api_url = "https://alkoteka.com/web-api/v1/city"
    catatog_api_url = "https://alkoteka.com/web-api/v1/product"
    catalog_urls = [
        "https://alkoteka.com/catalog/slaboalkogolnye-napitki-2",
    ]

    async def start(self):
        yield scrapy.Request(url=self.catalog_urls[0], callback=self.get_regions)

    def get_regions(self, response):
        # 1) Начинаем с первой страницы со списком регионов
        yield scrapy.Request(
            url=self.regions_api_url,
            callback=self.parse_regions,
            meta={"regions": []},  # здесь будем копить все регионы
        )

    def parse_regions(self, response):
        data = response.json()

        regions = response.meta["regions"]
        regions.extend(data["results"])

        # Пагинация
        if data.get("has_more_pages"):
            next_page = data.get("current_page", 1) + 1
            next_url = f"{self.regions_url}?page={next_page}"

            yield scrapy.Request(
                next_url,
                callback=self.parse_regions,
                meta={"regions": regions},
            )
            return

        # Когда страницы закончились — выбираем регион
        ok = self.choose_region(regions)
        if not ok:
            return  # ошибка уже залогирована

        # Стартуем каталог
        yield from self.start_catalog(response)

    def choose_region(self, regions):
        for region in regions:
            if region["name"] == self.target_region_name:
                self.selected_region_uuid = region["uuid"]
                self.logger.info(f"Выбран регион: {region['name']} / {region['uuid']}")
                return True

        self.logger.error("Нужный регион не найден!")
        return False

    def start_catalog(self, response):
        for u in self.catalog_urls:
            match = re.search(r"/catalog/([^/?#]+)", u)
            if not match:
                self.logger.error(f"Не смог получить категорию из URL: {u}")
                continue

            category_root = match.group(1)

            params = {
                "city_uuid": self.selected_region_uuid,
                "per_page": self.catalog_per_page,
                "page": 1,
                "root_category_slug": category_root,
            }

            api_url = self.catatog_api_url + "?" + urlencode(params)

            yield scrapy.Request(
                url=api_url,
                callback=self.parse_catalog,
                cb_kwargs={"category_root": category_root, "page": 1},
            )

    def parse_catalog(self, response, category_root, page):
        data = response.json()

        folder = "catalog_raw"
        os.makedirs(folder, exist_ok=True)

        filename = f"{folder}/{category_root}_page_{page}.json"
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        self.logger.info(f"[SAVED] {filename}")

        # Пагинация
        meta = data.get("meta")
        if meta and meta.get("has_more_pages"):
            next_page = page + 1

            params = {
                "city_uuid": self.selected_region_uuid,
                "per_page": self.catalog_per_page,
                "page": next_page,
                "root_category_slug": category_root,
            }

            api_url = self.catatog_api_url + "?" + urlencode(params)

            yield scrapy.Request(
                url=api_url,
                callback=self.parse_catalog,
                cb_kwargs={"category_root": category_root, "page": next_page},
            )

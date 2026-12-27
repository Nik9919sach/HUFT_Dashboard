"""Product list for the product filter: brand > category > variant.

A variant is one platform's listing of a product (platform + product ID). Each platform
gives the same pack its own ID, so the same pack on two platforms is two variants.
Brand, title and pack size come from the product master; the category comes from the
offtake files, because the master has none.
"""
import pandas as pd

PRODUCT_COLUMNS = ["product", "platform", "product_id", "item_id", "brand", "category", "variant", "size", "group"]


def variant_name(title, brand, product_id=None):
    """The product title with the brand name taken off the front."""
    if not isinstance(title, str) or not title.strip():
        return "Product " + str(product_id)
    title = title.strip()
    if brand and title.lower().startswith(brand.lower()):
        rest = title[len(brand):].strip(" -·")
        if rest:
            return rest
    return title


def build_products(huft, master):
    """One row per variant that sold at least one unit in the loaded days.

    huft: load.load_huft_offtake output. master: load.load_huft_master output.
    Columns: product (0, 1, 2 ... used as the key in the page files), platform, product_id,
    item_id (the ID in the platform's PO files),
    brand, category, variant, size, group (one number per brand + category).
    """
    sold = huft.loc[huft["units"] > 0, ["platform", "product_id", "category"]].drop_duplicates(["platform", "product_id"])
    master = master if "item_id" in master else master.assign(item_id="")
    out = sold.merge(master[["platform", "product_id", "item_id", "brand", "title", "size"]], on=["platform", "product_id"], how="left")
    out["brand"] = out["brand"].fillna("Other")
    out["size"] = out["size"].fillna("")
    out["item_id"] = out["item_id"].fillna("")
    out["variant"] = [variant_name(t, b, i) for t, b, i in zip(out["title"], out["brand"], out["product_id"])]
    out = out.sort_values(["brand", "category", "platform", "variant", "product_id"]).reset_index(drop=True)
    out["product"] = range(len(out))
    groups = {key: i for i, key in enumerate(sorted(set(zip(out["brand"], out["category"]))))}
    out["group"] = [groups[k] for k in zip(out["brand"], out["category"])]
    return out[PRODUCT_COLUMNS]

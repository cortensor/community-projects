def total(price, qty):
    # keep cents; round only the final sum
    return round(price * qty, 2)

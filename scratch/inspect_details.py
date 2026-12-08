with open('transactions/views.py', 'r', encoding='utf-8') as f:
    text = f.read()

print("FileResponse in views:", "FileResponse" in text)
print("Http404 in views:", "Http404" in text)

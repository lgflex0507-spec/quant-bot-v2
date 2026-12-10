# PC дээрх Ollama ба skill-үүдийг унших

Diagnostic-ийг **Ollama суусан компьютер дээр** ажиллуулна. Өөр cloud session
доторх localhost нь PC-ийн localhost биш.

## Команд

Repository-ийн үндсэн хавтас дотор Python 3.11+ ашиглана:

```powershell
python -B tools/local_inventory.py
```

Windows Python launcher ашигладаг бол:

```powershell
py -3 -B tools/local_inventory.py
```

Тусдаа skill directory байгаа бол түүний замыг ил тод өгч болно:

```powershell
python -B tools/local_inventory.py --skills-root 'D:\MySkills'
```

Command нь OS/Python, PATH дээрх executable presence, localhost Ollama
version/model metadata, тодорхой skill root-уудын `SKILL.md` parent нэрийг
JSON stdout-д гаргана. Skill-ийн instructions болон бусад file contents
уншихгүй. Хязгаарт хүрсэн scan-ийг бүрэн жагсаалт гэж үзэхгүй.

## Утгыг тайлбарлах

Ollama unreachable гэдэг нь script ажиллуулсан орчинд тухайн loopback
endpoint хариулаагүй гэсэн үг. PC дээр програм суулгаагүй гэсэн дүгнэлт биш:
service зогссон, өөр host/port хэрэглэсэн, өөр компьютер дээр ажиллуулсан
байж болно. Diagnostic өөрөө эдгээр тохиргоог өөрчлөхгүй.

Skill root missing/error гэдэг нь тэр directory-оос жагсаалт авч чадаагүй
гэсэн утгатай. Бүх боломжит plugin/skill installation-ийг оллоо гэж үзэхгүй.
Model metadata олдсон ч generation ажилласан эсвэл trading edge батлагдсан
гэсэн үг биш.

## Үйлдлийн хүрээ

Diagnostic нь fixed `127.0.0.1:11434` руу зөвхөн GET metadata request хийнэ.
HTTP proxy болон redirect ашиглахгүй. Model generation, pull, service start,
account/broker login, terminal attach, order placement хийхгүй. HTTP response
болон directory traversal нь хэмжээ/тооны хязгаартай.

API key, нууц үг, account number оруулах шаардлагагүй. Гаралт нь суулгасан
model/skill-ийн нэрс агуулж болох тул public repository-д commit хийхгүй.
Script файл хадгалахгүй; шаардлагатай хэсгийг хэрэглэгч өөрөө шалгаж хуваалцана.

## Албан ёсны баримт

- [Ollama GET /api/tags](https://docs.ollama.com/api/tags)
- [Ollama API, including GET /api/version](https://github.com/ollama/ollama/blob/main/docs/api.md)

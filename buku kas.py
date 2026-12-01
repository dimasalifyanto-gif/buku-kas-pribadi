
import html
import sqlite3
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

DB = "bukukas.db"
HOST = "127.0.0.1"
PORT = 8000

KATEGORI_KELUAR = [
    "Makan", "Transport", "Belanja", "Tagihan",
    "Hiburan", "Kesehatan", "Lainnya"
]

KATEGORI_MASUK = [
    "Gaji", "Bonus", "Usaha", "Hadiah", "Lainnya"
]


# =====================================
# DATABASE
# =====================================

def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transaksi (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tanggal TEXT NOT NULL,
                jenis TEXT NOT NULL,
                kategori TEXT NOT NULL,
                jumlah INTEGER NOT NULL,
                catatan TEXT DEFAULT ''
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS limit_bulanan (
                kategori TEXT PRIMARY KEY,
                jumlah INTEGER NOT NULL
            )
        """)


# =====================================
# FUNGSI BANTUAN
# =====================================

def rp(angka):
    return "Rp " + f"{int(angka):,}".replace(",", ".")


def e(teks):
    return html.escape(str(teks), quote=True)


def bulan_valid(teks):
    try:
        tahun, bulan = teks.split("-")

        if len(tahun) != 4 or not (1 <= int(bulan) <= 12):
            raise ValueError

        return f"{int(tahun):04d}-{int(bulan):02d}"

    except (ValueError, AttributeError):
        return date.today().strftime("%Y-%m")


# =====================================
# MENGAMBIL DATA
# =====================================

def ambil_transaksi(bulan):
    with db() as conn:
        return conn.execute("""
            SELECT * FROM transaksi
            WHERE tanggal LIKE ?
            ORDER BY tanggal DESC, id DESC
        """, (bulan + "%",)).fetchall()


def hitung_saldo(bulan):
    with db() as conn:
        hasil = conn.execute("""
            SELECT
                COALESCE(SUM(
                    CASE WHEN jenis = 'masuk'
                    THEN jumlah ELSE 0 END
                ), 0) AS pemasukan,

                COALESCE(SUM(
                    CASE WHEN jenis = 'keluar'
                    THEN jumlah ELSE 0 END
                ), 0) AS pengeluaran

            FROM transaksi
            WHERE tanggal LIKE ?
        """, (bulan + "%",)).fetchone()

    pemasukan = hasil["pemasukan"]
    pengeluaran = hasil["pengeluaran"]
    saldo = pemasukan - pengeluaran

    return pemasukan, pengeluaran, saldo


# =====================================
# MENYIMPAN TRANSAKSI
# =====================================

def simpan_transaksi(
    tanggal, jenis, kategori, jumlah, catatan=""
):
    date.fromisoformat(tanggal)

    if jenis not in ["masuk", "keluar"]:
        raise ValueError("Jenis transaksi tidak valid.")

    daftar_kategori = (
        KATEGORI_MASUK if jenis == "masuk"
        else KATEGORI_KELUAR
    )

    if kategori not in daftar_kategori:
        raise ValueError("Kategori tidak valid.")

    jumlah = int(jumlah)

    if jumlah <= 0:
        raise ValueError("Jumlah harus lebih dari nol.")

    with db() as conn:
        conn.execute("""
            INSERT INTO transaksi
            (tanggal, jenis, kategori, jumlah, catatan)
            VALUES (?, ?, ?, ?, ?)
        """, (tanggal, jenis, kategori, jumlah, catatan))


# =====================================
# MENGHAPUS TRANSAKSI
# =====================================

def hapus_transaksi(id_transaksi):
    with db() as conn:
        conn.execute(
            "DELETE FROM transaksi WHERE id = ?",
            (id_transaksi,)
        )


# =====================================
# LIMIT PENGELUARAN
# =====================================

def simpan_limit(kategori, jumlah):
    if kategori not in KATEGORI_KELUAR:
        raise ValueError("Kategori tidak valid.")

    jumlah = int(jumlah)

    if jumlah <= 0:
        raise ValueError("Limit harus lebih dari nol.")

    with db() as conn:
        conn.execute("""
            INSERT INTO limit_bulanan (kategori, jumlah)
            VALUES (?, ?)
            ON CONFLICT(kategori)
            DO UPDATE SET jumlah = excluded.jumlah
        """, (kategori, jumlah))


def ambil_limit():
    with db() as conn:
        data = conn.execute(
            "SELECT * FROM limit_bulanan"
        ).fetchall()

    return {
        item["kategori"]: item["jumlah"]
        for item in data
    }


# =====================================
# MEMBUAT HALAMAN DASHBOARD
# =====================================

def halaman_dashboard(bulan, pesan=""):

    pemasukan, pengeluaran, saldo = hitung_saldo(bulan)
    transaksi = ambil_transaksi(bulan)
    limits = ambil_limit()

    baris = ""

    for item in transaksi:

        jenis = (
            "Pemasukan" if item["jenis"] == "masuk"
            else "Pengeluaran"
        )

        kelas = (
            "masuk" if item["jenis"] == "masuk"
            else "keluar"
        )

        tanda = "+" if item["jenis"] == "masuk" else "-"

        baris += f"""
        <tr>
            <td>{e(item['tanggal'])}</td>
            <td><span class="tag {kelas}">{jenis}</span></td>
            <td>{e(item['kategori'])}</td>
            <td>{e(item['catatan']) or '-'}</td>
            <td class="{kelas}">{tanda}{rp(item['jumlah'])}</td>
            <td>
                <form method="post" action="/hapus"
                onsubmit="return confirm('Hapus transaksi ini?')">

                    <input type="hidden" name="id"
                    value="{item['id']}">

                    <input type="hidden" name="bulan"
                    value="{e(bulan)}">

                    <button class="hapus">Hapus</button>
                </form>
            </td>
        </tr>
        """

    if not baris:
        baris = """
        <tr>
            <td colspan="6" class="kosong">
                Belum ada transaksi.
            </td>
        </tr>
        """

    opsi_masuk = "".join(
        f'<option value="{e(k)}">{e(k)}</option>'
        for k in KATEGORI_MASUK
    )

    opsi_keluar = "".join(
        f'<option value="{e(k)}">{e(k)}</option>'
        for k in KATEGORI_KELUAR
    )

    limit_html = ""

    for kategori in KATEGORI_KELUAR:

        if kategori in limits:

            with db() as conn:
                total = conn.execute("""
                    SELECT COALESCE(SUM(jumlah), 0) AS total
                    FROM transaksi
                    WHERE tanggal LIKE ?
                    AND jenis = 'keluar'
                    AND kategori = ?
                """, (bulan + "%", kategori)).fetchone()["total"]

            batas = limits[kategori]
            persen = min(100, int(total * 100 / batas))

            limit_html += f"""
            <p>
                <b>{e(kategori)}</b><br>
                {rp(total)} dari {rp(batas)}
            </p>

            <div class="progress">
                <div style="width:{persen}%"></div>
            </div>
            """

    if not limit_html:
        limit_html = "<p>Belum ada limit pengeluaran.</p>"

    pesan_html = (
        f'<div class="pesan">{e(pesan)}</div>'
        if pesan else ""
    )

    return f"""
<!DOCTYPE html>
<html lang="id">

<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">

<title>Buku Kas Pribadi</title>

<style>

* {{
    box-sizing: border-box;
}}

body {{
    margin: 0;
    padding: 20px;
    background: #f4f6fb;
    color: #1f2937;
    font-family: Arial, sans-serif;
}}

.container {{
    max-width: 1100px;
    margin: auto;
}}

h1 {{
    margin-bottom: 5px;
}}

.card {{
    background: white;
    padding: 20px;
    border-radius: 12px;
    margin-bottom: 20px;
    border: 1px solid #e5e7eb;
}}

.grid {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 15px;
}}

.stat {{
    background: white;
    padding: 20px;
    border-radius: 12px;
    border: 1px solid #e5e7eb;
}}

.stat p {{
    color: #6b7280;
}}

.stat h2 {{
    font-size: 21px;
}}

.masuk {{
    color: #15803d;
}}

.keluar {{
    color: #dc2626;
}}

.saldo {{
    color: #2563eb;
}}

.layout {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
}}

input, select {{
    width: 100%;
    padding: 11px;
    margin: 7px 0 14px;
    border: 1px solid #d1d5db;
    border-radius: 7px;
}}

label {{
    font-weight: bold;
    font-size: 14px;
}}

button {{
    background: #2563eb;
    color: white;
    padding: 11px 16px;
    border: none;
    border-radius: 7px;
    cursor: pointer;
}}

.hapus {{
    background: #fee2e2;
    color: #991b1b;
    padding: 7px 10px;
}}

table {{
    width: 100%;
    border-collapse: collapse;
    min-width: 700px;
}}

th, td {{
    padding: 12px;
    border-bottom: 1px solid #e5e7eb;
    text-align: left;
}}

.table-wrap {{
    overflow-x: auto;
}}

.tag {{
    background: #eee;
    padding: 5px 8px;
    border-radius: 15px;
    font-size: 12px;
}}

.kosong {{
    text-align: center;
    color: #6b7280;
}}

.progress {{
    height: 9px;
    background: #e5e7eb;
    border-radius: 10px;
    overflow: hidden;
}}

.progress div {{
    height: 100%;
    background: #2563eb;
}}

.pesan {{
    padding: 12px;
    background: #dbeafe;
    color: #1d4ed8;
    border-radius: 8px;
    margin-bottom: 15px;
}}

@media(max-width: 750px) {{
    .grid, .layout {{
        grid-template-columns: 1fr;
    }}

    body {{
        padding: 12px;
    }}
}}

</style>
</head>

<body>

<div class="container">

<header>
    <h1>📒 Buku Kas Pribadi</h1>
    <p>Kelola pemasukan dan pengeluaranmu.</p>
</header>

{pesan_html}

<div class="card">

    <form method="get">

        <label>Pilih Bulan</label>

        <input type="month"
        name="bulan"
        value="{e(bulan)}">

        <button type="submit">Tampilkan</button>

    </form>

</div>

<div class="grid">

    <div class="stat">
        <p>Total Pemasukan</p>
        <h2 class="masuk">{rp(pemasukan)}</h2>
    </div>

    <div class="stat">
        <p>Total Pengeluaran</p>
        <h2 class="keluar">{rp(pengeluaran)}</h2>
    </div>

    <div class="stat">
        <p>Saldo</p>
        <h2 class="saldo">{rp(saldo)}</h2>
    </div>

</div>

<br>

<div class="layout">

    <div class="card">

        <h2>Tambah Transaksi</h2>

        <form method="post" action="/tambah">

            <input type="hidden" name="bulan"
            value="{e(bulan)}">

            <label>Tanggal</label>
            <input type="date"
            name="tanggal"
            value="{date.today().isoformat()}"
            required>

            <label>Jenis Transaksi</label>

            <select name="jenis" id="jenis"
            onchange="ubahKategori()">

                <option value="masuk">Pemasukan</option>
                <option value="keluar">Pengeluaran</option>

            </select>

            <label>Kategori</label>

            <select name="kategori" id="kategori">
                {opsi_masuk}
            </select>

            <label>Jumlah Rupiah</label>

            <input type="number"
            name="jumlah"
            min="1"
            placeholder="Contoh: 50000"
            required>

            <label>Catatan</label>

            <input type="text"
            name="catatan"
            placeholder="Catatan transaksi">

            <button type="submit">
                Simpan Transaksi
            </button>

        </form>

    </div>

    <div class="card">

        <h2>Limit Pengeluaran</h2>

        <form method="post" action="/limit">

            <input type="hidden" name="bulan"
            value="{e(bulan)}">

            <label>Kategori</label>

            <select name="kategori">
                {opsi_keluar}
            </select>

            <label>Batas Rupiah</label>

            <input type="number"
            name="jumlah"
            min="1"
            placeholder="Contoh: 500000"
            required>

            <button type="submit">
                Simpan Limit
            </button>

        </form>

        <hr>

        <h3>Pemantauan Limit</h3>

        {limit_html}

    </div>

</div>

<div class="card">

<h2>Riwayat Transaksi</h2>

<input
    type="text"
    id="cariTransaksi"
    placeholder="Cari kategori atau catatan..."
    onkeyup="cariRiwayat()"
>

<div class="table-wrap">

        <table>

            <thead>
                <tr>
                    <th>Tanggal</th>
                    <th>Jenis</th>
                    <th>Kategori</th>
                    <th>Catatan</th>
                    <th>Jumlah</th>
                    <th>Aksi</th>
                </tr>
            </thead>

            <tbody>
                {baris}
            </tbody>

        </table>

    </div>

</div>

<p>Data tersimpan di database lokal bukukas.db.</p>

</div>

<script>

const kategoriMasuk = {KATEGORI_MASUK!r};
const kategoriKeluar = {KATEGORI_KELUAR!r};

function ubahKategori() {{

    const jenis = document.getElementById("jenis").value;

    const daftar = jenis === "masuk"
        ? kategoriMasuk
        : kategoriKeluar;

    const pilihan = document.getElementById("kategori");

    pilihan.innerHTML = "";

    daftar.forEach(function(nama) {{

        const opsi = document.createElement("option");

        opsi.value = nama;
        opsi.textContent = nama;

        pilihan.appendChild(opsi);

    }});

}}

function cariRiwayat() {{

    const input = document.getElementById("cariTransaksi");
    const filter = input.value.toLowerCase();

    const tabel = document.querySelector("table tbody");
    const baris = tabel.getElementsByTagName("tr");

    for (let i = 0; i < baris.length; i++) {{

        const teks = baris[i].textContent.toLowerCase();

        baris[i].style.display =
            teks.includes(filter) ? "" : "none";

    }}

}}
</script>

</body>
</html>
"""


# =====================================
# SERVER APLIKASI
# =====================================

class BukuKasHandler(BaseHTTPRequestHandler):

    def kirim_halaman(self, isi):
        data = isi.encode("utf-8")

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()

        self.wfile.write(data)

    def do_GET(self):

        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        bulan = bulan_valid(
            params.get(
                "bulan",
                [date.today().strftime("%Y-%m")]
            )[0]
        )

        self.kirim_halaman(
            halaman_dashboard(bulan)
        )

    def do_POST(self):

        panjang = int(
            self.headers.get("Content-Length", 0)
        )

        data = self.rfile.read(panjang).decode("utf-8")
        form = parse_qs(data)

        bulan = bulan_valid(
            form.get(
                "bulan",
                [date.today().strftime("%Y-%m")]
            )[0]
        )

        try:

            if self.path == "/tambah":

                simpan_transaksi(
                    form.get("tanggal", [""])[0],
                    form.get("jenis", [""])[0],
                    form.get("kategori", [""])[0],
                    form.get("jumlah", ["0"])[0],
                    form.get("catatan", [""])[0]
                )

                pesan = "Transaksi berhasil disimpan."

            elif self.path == "/hapus":

                hapus_transaksi(
                    int(form.get("id", ["0"])[0])
                )

                pesan = "Transaksi berhasil dihapus."

            elif self.path == "/limit":

                simpan_limit(
                    form.get("kategori", [""])[0],
                    form.get("jumlah", ["0"])[0]
                )

                pesan = "Limit berhasil disimpan."

            else:

                pesan = "Permintaan tidak dikenal."

        except (ValueError, sqlite3.Error) as error:

            pesan = "Terjadi kesalahan: " + str(error)

        self.kirim_halaman(
            halaman_dashboard(bulan, pesan)
        )

    def log_message(self, format, *args):
        print("[Buku Kas] " + format % args)


# =====================================
# MENJALANKAN APLIKASI
# =====================================

def main():

    init_db()

    server = HTTPServer(
        (HOST, PORT),
        BukuKasHandler
    )

    print("=" * 45)
    print("BUKU KAS PRIBADI BERHASIL DIJALANKAN")
    print("Buka browser:")
    print("http://127.0.0.1:8000")
    print("Tekan CTRL + C untuk menghentikan aplikasi.")
    print("=" * 45)

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nAplikasi Buku Kas dihentikan.")

    finally:
        server.server_close()


if __name__ == "__main__":
    main()

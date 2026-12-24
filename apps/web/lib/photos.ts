/**
 * The photo of a paper, ready to be sent: upright, light enough for a phone's network, in a
 * format Pilao reads (an iPhone keeps its photos in HEIC). Drawn by the browser itself.
 */

const PHOTO = /\.(jpe?g|png|heic|heif|webp)$/i;
const SIDE = 2400; // pixels: small print stays readable
const LIGHT = 1_500_000; // bytes: below, a JPEG goes as it is

export function isPhoto(file: { name: string; type: string }): boolean {
  return file.type.startsWith("image/") || PHOTO.test(file.name);
}

/** Photos just taken, numbered after ``before``: a phone names them all « image.jpg », and none
 * may replace another. */
export function numbered(photos: File[], before: number): File[] {
  return photos.map((photo, i) => {
    const ext = photo.name.split(".").pop() ?? "jpg";
    return new File([photo], `Photo ${before + i + 1}.${ext}`, {
      type: photo.type,
    });
  });
}

/** The width and height once the longest side is at most ``side``. */
export function fitted(
  width: number,
  height: number,
  side = SIDE,
): [number, number] {
  const ratio = Math.min(1, side / Math.max(width, height));
  return [Math.round(width * ratio), Math.round(height * ratio)];
}

export async function lightPhoto(file: File): Promise<File> {
  if (/^image\/(jpeg|png)$/.test(file.type) && file.size <= LIGHT) return file;
  try {
    const image = await createImageBitmap(file, {
      imageOrientation: "from-image",
    });
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = fitted(image.width, image.height);
    canvas
      .getContext("2d")
      ?.drawImage(image, 0, 0, canvas.width, canvas.height);
    image.close();
    const blob = await new Promise<Blob | null>((done) =>
      canvas.toBlob(done, "image/jpeg", 0.88),
    );
    if (!blob) return file;
    const name = file.name.replace(/\.[^.]+$/, "");
    return new File([blob], `${name}.jpg`, { type: "image/jpeg" });
  } catch {
    return file; // the browser cannot open it: the server says what it thinks of it
  }
}

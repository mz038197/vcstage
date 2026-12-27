// Makes the image that VCStage sends out of a file of the student. The new JPEG has only the picture: not the place
// where a photo was taken, and nothing else from the camera. It uses nothing of the other files.

const IMAGE_SIDE = 1600;   // pixels of the long side, at most. A smaller image does not grow
const IMAGE_QUALITY = 0.9;

// Gives {mime_type, data: base64}, as /api/chat takes it. It throws when the browser cannot open the file.
async function shrinkImage(file){
  const bitmap = await createImageBitmap(file, {imageOrientation: "from-image"});   // of an animation, the first picture
  try {
    const scale = Math.min(1, IMAGE_SIDE / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const pen = canvas.getContext("2d");
    pen.fillStyle = "#fff";   // a JPEG has no transparent parts: without this they are black
    pen.fillRect(0, 0, canvas.width, canvas.height);
    pen.imageSmoothingQuality = "high";
    pen.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const [head, data] = canvas.toDataURL("image/jpeg", IMAGE_QUALITY).split(",");
    if (head !== "data:image/jpeg;base64" || !data) throw new Error("no image");
    return {mime_type: "image/jpeg", data};
  } finally { bitmap.close(); }
}

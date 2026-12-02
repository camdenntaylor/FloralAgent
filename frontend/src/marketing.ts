export const MARKETING_IMAGES = [
  '/marketing/IMG_5155.jpg',
  '/marketing/IMG_3781.jpg',
  '/marketing/IMG_1657.jpg',
  '/marketing/2G0A1356.jpg',
  '/marketing/IMG_4079.jpg',
  '/marketing/IMG_6162.jpg',
  '/marketing/6L8A0915.jpg',
  '/marketing/IMG_4553.jpg',
] as const;

export const STRIP_IMAGES = MARKETING_IMAGES.slice(1, 5);
export const MOSAIC_IMAGES = MARKETING_IMAGES.slice(4, 7);

"""
RecommenderSystem.py - Student Template for Image Recommendation System

This class implements the recommendation system for Phase 2 and Phase 3 of the project.
It uses CLIP embeddings to find similar images and generate transition paths.

IMPORTANT NOTES FOR STUDENTS:
- Fill in the methods below with your own implementation
- Keep the method signatures exactly as shown (parameters and return types)
- You can add helper methods if needed
- The cosine_similarity function is provided for your convenience


Phases:
- Phase 2: find_similar_images() - Find k most similar images
- Phase 3: find_transition_prompts() - Find path connecting two images
"""

import json
from datetime import datetime
import heapq
import os
import time
from array import array

K = 10                  # imatges semblants que es guarden per a cada imatge
MIN_SIMILARITY = 0.7    # similitud minima perque hi hagi aresta al graf
TIME_BUDGET = 480       # segons maxims de preprocess (el limit es de 600)
SCALE = 1 << 14         # els decimals es passen a enters multiplicant per 2^14
HALF = 1 << 31          # es suma a cada casella de 32 bits perque no sigui negativa


class Gallery:
    """Minimal result container: find_similar_images() must return an object
    with an `images` attribute holding the list of UUIDs (you can also use your
    own Gallery class, as long as it has `images`)."""

    def __init__(self):
        self.gallery_name = ""
        self.description = ""
        self.created_date = datetime.now().strftime("%Y-%m-%d")
        self.images = []


class RecommenderSystem:
    """
    Recommender system for finding similar images and generating transition paths.

    Attributes:
        
        vectors_path: Path to the JSON file containing CLIP vectors
    """

    def __init__(self, vectors_path: str, image_data=None, image_id=None):
        """
        Initialize the recommender system by loading CLIP vectors.

        Args:
            vectors_path: Path to JSON file with CLIP embeddings
                         Format: {"vectors": {"uuid": {"image_embedding": [...], "text_embedding": [...] or None}, ...}}
            image_data: (Optional) ImageData instance from Phase 1 for metadata access
            image_id: (Optional) ImageID instance from Phase 1 for UUID mapping
        """
        self.start = time.perf_counter()
        with open(vectors_path, "r", encoding="utf-8") as f:
            data = json.load(f)["vectors"]

        # Amb els vectors normalitzats (longitud 1), el cosinus es el producte escalar
        self.names = list(data)
        self.position = {name: i for i, name in enumerate(self.names)}
        self.vectors = []
        for name in self.names:
            vec = data[name]["image_embedding"]
            norm = sum([x * x for x in vec]) ** 0.5 or 1.0
            self.vectors.append(array("i", [round(x / norm * SCALE) for x in vec]))

        self.prompts = self._load_prompts(image_data, image_id)
        self.columns = []
        self.similar = {}
        self.graph = {}

    def _load_prompts(self, image_data, image_id):
        """Diccionari nom de fitxer (sense .png) -> prompt, nomes si en te."""
        prompts = {}
        if image_data is None or image_id is None:
            return prompts
        for file in image_id:
            name = os.path.splitext(os.path.basename(file))[0]
            prompt = image_data.get_prompt(image_id.get_uuid(file))
            if prompt != "None" and name in self.position:
                prompts[name] = prompt
        return prompts

    def preprocess(self):
        """
        Preprocess and prepare data structures for efficient queries.

        This method is called once before running Phase 2/3 queries.
        Use it to build indexes or prepare other data structures
        that will speed up similarity computations.

        """
        self._build_columns()
        # Si la maquina es lenta parem a temps: el que falti es calcula a la consulta
        for name in self.names:
            if time.perf_counter() - self.start > TIME_BUDGET:
                break
            sims = self._similarities(name)
            self.similar[name] = self._top(name, sims, K)
            if name in self.prompts:
                self.graph[name] = self._edges(name, sims)

    def _build_columns(self):
        """
        Guarda la matriu de vectors per columnes. Cada columna (un valor de cada
        imatge) es un sol enter molt gran, amb 32 bits per imatge. Multiplicar
        aquest enter per un numero multiplica els 10.000 valors de cop, i es
        molt mes rapid que fer 10.000 productes escalars.
        """
        size = 4 * len(self.names)
        self.offset = int.from_bytes(array("I", [HALF]) * len(self.names), "little")
        self.columns = []
        for column in zip(*self.vectors):
            packed = array("I", [x + HALF for x in column])
            self.columns.append(int.from_bytes(packed, "little") - self.offset)
        self.size = size

    def _similarities(self, name):
        """Similitud (escalada) de la imatge amb totes: suma de valor x columna."""
        total = self.offset
        for value, column in zip(self.vectors[self.position[name]], self.columns):
            total += value * column
        return array("I", total.to_bytes(self.size, "little"))


    @staticmethod
    def cosine_similarity(vec_a, vec_b):
        """
        Compute cosine similarity between two vectors.

        Cosine similarity measures the angle between vectors:
        - 1.0 = identical direction (very similar)
        - 0.0 = perpendicular (not related)
        - -1.0 = opposite direction (very different)

        Args:
            vec_a: First vector (list of floats)
            vec_b: Second vector (list of floats)

        Returns:
            float: Cosine similarity score between -1.0 and 1.0

        Formula:
            similarity = (a · b) / (||a|| * ||b||)
            where · is dot product and ||a|| is the magnitude (norm) of vector a

        Implementation tips:
        - Handle edge cases: empty vectors, zero norms
        """
        # Calculate dot product
        dot = sum(a * b for a, b in zip(vec_a, vec_b))

        # Calculate magnitudes (norms)
        norm_a = sum(a * a for a in vec_a) ** 0.5
        norm_b = sum(b * b for b in vec_b) ** 0.5

        # Return similarity (handle division by zero)
        return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0

    def find_similar_images(self, query_uuid: str, k: int = 10) -> Gallery:
        """
        Find k most similar images to a query image.

        PHASE 2: This is the main evaluation method for Phase 2.

        Args:
            query_uuid: UUID of the query image
            k: Number of similar images to return (default 10)

        Returns:
            Gallery object with images field containing top-k similar UUIDs
            ordered from most to least similar

        Example:
            system = RecommenderSystem("vectors.json")
            system.preprocess()
            gallery = system.find_similar_images("uuid_123", k=10)
            print(gallery.images)  # ['uuid_45', 'uuid_67', ..., 'uuid_99']

        Evaluation:
        - Metric: Recall@100 (your top-10 vs ground truth top-100)
        - Timing: Tested on 1,000 queries
        - Scoring: 25 pts for precision + 15 pts for speed

        """
        gallery = Gallery()
        if query_uuid not in self.position:
            return gallery
        if k > K or query_uuid not in self.similar:
            gallery.images = self._top(query_uuid, self._similarities(query_uuid), k)
        else:
            gallery.images = self.similar[query_uuid][:k]
        return gallery

    def _top(self, name, sims, k):
        best = heapq.nlargest(k + 1, zip(sims, self.names))
        return [n for _, n in best if n != name][:k]

    def find_transition_prompts(self, uuid_1: str, uuid_2: str) -> list:
        """
        Find a transition path of prompts connecting two images.

        PHASE 3: This is the main evaluation method for Phase 3.

        Args:
            uuid_1: Starting image UUID
            uuid_2: Destination image UUID

        Returns:
            List of prompts describing the visual transition from uuid_1 to uuid_2
            First element should be prompt of uuid_1, last should be prompt of uuid_2
            Length of list represents number of transition steps

        Example:
            prompts = system.find_transition_prompts(uuid_start, uuid_end)
            # Returns: [
            #   "a cat in the snow",          # uuid_start
            #   "an animal in the snow",      # intermediate
            #   "a creature in the snow",     # intermediate
            #   "a dragon in the snow",       # intermediate
            #   "a dragon by a mountain",     # uuid_end
            # ]

        Evaluation:
        - Metric: Word overlap (how many words match ground truth)
        - Timing: Tested on 3 transitions
        - Scoring: 30 pts for quality + 10 pts for speed

        Algorithm overview:
        1. Get prompts for both images (use image_data if available)
        2. Extract meaningful words from prompts (stop word removal)
        3. Build a graph where nodes are images and edges connect similar images
        4. Return prompts along a path

        Key considerations:
        - Path quality: Should gradually transition from uuid_1 to uuid_2
        - Path length: Shorter paths are faster but may skip important intermediates
        """
        path = []
        if uuid_1 in self.prompts and uuid_2 in self.prompts:
            path = self._shortest_path(uuid_1, uuid_2)
        if not path:
            path = [uuid_1, uuid_2]      # sense cami: nomes els extrems
        return [self.prompts[n] for n in path if n in self.prompts]

    def _edges(self, name, sims):
        """Arestes del node: llista de (vei, cost), amb cost = 1 - similitud."""
        one = SCALE * SCALE
        minimum = HALF + MIN_SIMILARITY * one
        return [(other, max(0.0, 1.0 - (s - HALF) / one))
                for s, other in zip(sims, self.names)
                if s >= minimum and other in self.prompts and other != name]

    def _shortest_path(self, start, end):
        """Dijkstra amb cua de prioritat. Retorna [] si no hi ha cami."""
        cost = {start: 0.0}
        previous = {}
        done = set()
        queue = [(0.0, start)]
        while queue:
            current_cost, node = heapq.heappop(queue)
            if node == end:
                path = [end]
                while path[-1] != start:
                    path.append(previous[path[-1]])
                return path[::-1]
            if node in done:
                continue
            done.add(node)
            if node not in self.graph:
                self.graph[node] = self._edges(node, self._similarities(node))
            for other, weight in self.graph[node]:
                new_cost = current_cost + weight
                if new_cost < cost.get(other, float("inf")):
                    cost[other] = new_cost
                    previous[other] = node
                    heapq.heappush(queue, (new_cost, other))
        return []


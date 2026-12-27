class Rack:
    def __init__(self, capacity, count=0):
        if not 0 <= count <= capacity:
            raise ValueError("invalid starting stock")
        self.capacity = capacity
        self.count = count

    @property
    def space(self):
        return self.capacity - self.count

    def take(self, units):
        if units <= 0 or units > self.count:
            raise ValueError("insufficient stock or invalid quantity")
        self.count -= units

    def put(self, units):
        if units <= 0 or units > self.space:
            raise ValueError("insufficient space or invalid quantity")
        self.count += units
